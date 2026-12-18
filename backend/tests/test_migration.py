"""scripts/migrate_to_tenants.py on a legacy-shaped (single-tenant, pre-tenancy) database."""
import json

import pytest

from app import repo
from app.db import get_db, new_id
from scripts.migrate_to_tenants import OWNED, migrate


@pytest.fixture
async def legacy():
    db = get_db()
    await db.hiring_managers.insert_many([{"_id": "h1", "name": "Meera", "email": "m@x.com"}])
    await db.candidates.insert_many([{"_id": f"c{i}", "name": f"Cand {i}", "status": "applied"} for i in (1, 2, 3)])
    await db.documents.insert_many([{"_id": f"d{i}", "candidate_id": "c1", "name": "Resume", "received": False} for i in (1, 2)])
    await db.interviews.insert_many([{"_id": "i1", "candidate_id": "c1", "starts_at": "2027-01-01T10:00", "status": "scheduled"}])
    await db.messages.insert_many([{"_id": "m1", "candidate_id": "c1", "direction": "out"}])
    await db.counters.insert_many([{"_id": "c", "n": 3}, {"_id": "d", "n": 2}, {"_id": "h", "n": 1}, {"_id": "i", "n": 1}, {"_id": "m", "n": 1}])
    await db.candidates.create_index([("status", 1)])  # a pre-tenant index
    return {c: sorted(d["_id"] for d in await db[c].find({}).to_list(None)) for c in OWNED}


async def test_dry_run_changes_nothing(legacy, tmp_path):
    r = await migrate(None, None, False)
    assert r["collections"]["candidates"] == {"total": 3, "unstamped": 3}
    assert sorted(r["legacy_counters"]) == ["c", "d", "h", "i", "m"]
    assert await get_db().candidates.count_documents({"tenant_id": {"$exists": True}}) == 0
    assert await get_db().tenants.count_documents({}) == 0 and await get_db().users.count_documents({}) == 0


def _cli(module, *args):
    import os, subprocess, sys
    from pathlib import Path
    assert os.environ["MONGODB_DB"].startswith("tag_test_")
    return subprocess.run([sys.executable, "-m", module, *args], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, env=os.environ)


async def test_real_cli_dry_run_then_apply_then_admin_can_log_in(legacy, client, tmp_path):
    """Run exactly as the operator would (subprocess, inside platform()); then prove the migrated tenant is usable via the API."""
    dry = _cli("scripts.migrate_to_tenants")
    assert dry.returncode == 0, dry.stderr
    assert "DRY RUN" in dry.stdout and "candidates       total=3     unstamped=3" in dry.stdout
    assert await get_db().candidates.count_documents({"tenant_id": {"$exists": True}}) == 0

    r = _cli("scripts.migrate_to_tenants", "--apply", "--tenant-name", "Acme", "--admin-email", "admin@acme.com", "--backup-dir", str(tmp_path / "bk"))
    assert r.returncode == 0, r.stderr + r.stdout
    import re
    token = re.search(r"shown once\): (\S+)", r.stdout).group(1)

    from tests.helpers import PW, login
    assert (await client.post("/api/auth/accept-invite", json={"token": token, "password": PW})).status_code == 200
    h = await login(client, "admin@acme.com")
    page = (await client.get("/api/candidates", headers=h)).json()
    assert page["total"] == 3 and [c["ref"] for c in page["items"]] == ["c1", "c2", "c3"]
    created = await client.post("/api/candidates", headers=h, json={"name": "New", "email": "n@x.com", "role": "QA"})
    assert created.json()["ref"] == "c4"  # counters continued from the legacy database
    d = (await client.get("/api/candidates/c1", headers=h)).json()  # legacy ids keep working in URLs
    assert len(d["documents"]) == 2 and d["interviews"][0]["id"] == "i1"
    assert (await client.get("/api/admin/members", headers=h)).json()["total"] == 1


async def test_backfill_interviewer_id_is_per_tenant(client):
    """Two tenants with a same-named hiring manager: each interview must map to its OWN tenant's manager."""
    from app import tenants
    from app.db import new_id
    ids = {}
    for name in ("A", "B"):
        tid = (await tenants.create_tenant(name))["_id"]
        with repo.tenant_context(tid):
            hm, cand = await new_id("h"), await new_id("c")
            await repo.insert("hiring_managers", {"_id": hm, "name": "Pat", "email": "p@x.com"})
            await repo.insert("candidates", {"_id": cand, "name": "C", "status": "applied"})
            iv = await new_id("i")
            await repo.insert("interviews", {"_id": iv, "candidate_id": cand, "starts_at": "2027-01-01T10:00", "status": "scheduled", "interviewer": "Pat"})
        ids[name] = (tid, hm, iv)
    assert "would set 1" in _cli("scripts.backfill_interviewer_id").stdout
    r = _cli("scripts.backfill_interviewer_id", "--apply")
    assert r.returncode == 0, r.stderr
    for tid, hm, iv in ids.values():
        with repo.tenant_context(tid):
            assert (await repo.get("interviews", iv))["interviewer_id"] == hm
    assert "set 0" in _cli("scripts.backfill_interviewer_id", "--apply").stdout  # idempotent


async def test_apply_needs_names(legacy):
    with pytest.raises(ValueError):
        await migrate(None, "a@x.com", True)


async def test_apply_migrates_without_loss_and_is_idempotent(legacy, tmp_path):
    db = get_db()
    r = await migrate("Acme", "Admin@Acme.com", True, tmp_path / "bk")
    tid = r["tenant_id"]

    for c, ids in legacy.items():  # same rows, same _ids, all stamped
        rows = await db[c].find({}).to_list(None)
        assert sorted(d["_id"] for d in rows) == ids and all(d["tenant_id"] == tid for d in rows), c
    assert {d["ref"] for d in await db.candidates.find({}).to_list(None)} == {"c1", "c2", "c3"}

    # counters carried over per tenant; the next candidate continues at c4
    assert await db.counters.count_documents({"_id": {"$in": ["c", "d", "h", "i", "m"]}}) == 0
    with repo.tenant_context(tid):
        nid = await new_id("c")
    assert nid == f"{tid}-c4"

    # the tenant's data is reachable the normal (scoped) way; another tenant sees none of it
    with repo.tenant_context(tid):
        assert await repo.count("candidates") == 3
    with repo.tenant_context("t999"):
        assert await repo.count("candidates") == 0 and await repo.find("documents") == []

    # first admin: invited (no password yet), only the token's hash stored
    u = await db.users.find_one({"email": "admin@acme.com"})
    m = await db.memberships.find_one({"tenant_id": tid, "user_id": u["_id"]})
    assert u["password_hash"] is None and m["role"] == "tenant_admin" and m["status"] == "invited"
    assert r["invite_token"] and r["invite_token"] not in json.dumps(m, default=str)

    # old pre-tenant index gone, tenant-prefixed ones present
    names = set((await db.candidates.index_information()))
    assert "status_1" not in names and "tenant_id_1_ref_1" in names

    # backup holds every pre-migration row (no tenant_id yet)
    assert len(json.loads((tmp_path / "bk" / "candidates.json").read_text())) == 3
    assert "tenant_id" not in json.loads((tmp_path / "bk" / "candidates.json").read_text())[0]

    # re-run: nothing changes, no second tenant/admin/token
    r2 = await migrate("Acme", "admin@acme.com", True, tmp_path / "bk2")
    assert r2["tenant_id"] == tid and r2["invite_token"] is None
    assert await db.tenants.count_documents({}) == 1 and await db.memberships.count_documents({}) == 1
    assert sorted(d["_id"] for d in await db.candidates.find({}).to_list(None)) == legacy["candidates"]
    assert (await db.counters.find_one({"_id": f"{tid}:c"}))["n"] == 4  # not reset or double-counted by the re-run
