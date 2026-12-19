"""Move a single-tenant TAG database into one tenant, without losing data.

Run from backend/:
  python -m scripts.migrate_to_tenants                                              # DRY RUN: reads only, prints what would change
  python -m scripts.migrate_to_tenants --apply --tenant-name "Acme" --admin-email a@acme.com [--backup-dir DIR]

Targets whatever MONGODB_URI / MONGODB_DB point at (backend/.env). Apply = backup first, then stamp tenant_id, set candidate
`ref`, carry counters over, create the tenant + its first Tenant Admin invite, swap indexes, verify. Idempotent: re-running
only touches what is still unmigrated. Existing `_id`s are never changed.
"""
import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

from bson import json_util
from pymongo.errors import OperationFailure

from app import repo
from app.db import get_db
from app.members import invite_member
from app.tenants import create_tenant

OWNED = ["hiring_managers", "candidates", "documents", "interviews", "onboarding", "messages", "activities"]
LEGACY_COUNTERS = ["h", "c", "d", "i", "o", "m", "a"]  # bare-prefix counters of the single-tenant app
OLD_INDEXES = {  # created by the previous (pre-tenant) ensure_indexes
    "candidates": ["status_1"], "documents": ["candidate_id_1"], "onboarding": ["candidate_id_1"],
    "interviews": ["candidate_id_1_starts_at_1", "status_1_starts_at_1"],
    "messages": ["candidate_id_1_created_at_1"], "activities": ["candidate_id_1_created_at_-1"],
}
NOT_STAMPED = {"tenant_id": {"$exists": False}}


async def migrate(tenant_name: str | None, admin_email: str | None, apply: bool, backup_dir: Path | None = None) -> dict:
    db = get_db()
    report = {"applied": apply, "collections": {}, "legacy_counters": [], "tenant_id": None, "invite_token": None, "backup": None}
    for c in OWNED:
        report["collections"][c] = {"total": await db[c].count_documents({}), "unstamped": await db[c].count_documents(NOT_STAMPED)}
    report["legacy_counters"] = [d["_id"] async for d in db.counters.find({"_id": {"$in": LEGACY_COUNTERS}})]
    if not apply:
        return report
    if not tenant_name or not admin_email:
        raise ValueError("--apply needs --tenant-name and --admin-email")

    # 1. backup everything we may touch, and check the files hold every row, before the first write
    backup_dir = Path(backup_dir or Path("backups") / datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup_dir.mkdir(parents=True, exist_ok=True)
    for c in OWNED + ["counters"]:
        rows = await db[c].find({}).to_list(None)
        (backup_dir / f"{c}.json").write_text(json_util.dumps(rows), encoding="utf-8")
        assert len(json_util.loads((backup_dir / f"{c}.json").read_text(encoding="utf-8"))) == len(rows), f"backup of {c} incomplete"
    report["backup"] = str(backup_dir)

    # 2. tenant (reuse by name so a re-run resumes), then its first admin
    existing = await repo.find_one("tenants", {"name": tenant_name.strip()})
    tenant = existing or await create_tenant(tenant_name)
    tid = report["tenant_id"] = tenant["_id"]
    report["invite_token"] = await invite_member(tid, admin_email, admin_email, "tenant_admin")

    # 3. stamp rows (candidates also get their short ref = the old id, so c1 stays c1)
    for c in OWNED:
        fields = {"tenant_id": tid, "ref": "$_id"} if c == "candidates" else {"tenant_id": tid}
        await db[c].update_many(NOT_STAMPED, [{"$set": fields}])

    # 4. counters: bare "c" -> "<tenant>:c" so new ids continue (c4 ...) per tenant
    for prefix in report["legacy_counters"]:
        old = await db.counters.find_one({"_id": prefix})
        await db.counters.update_one({"_id": f"{tid}:{prefix}"}, {"$max": {"n": old["n"]}}, upsert=True)
        await db.counters.delete_one({"_id": prefix})

    # 5. indexes: drop the pre-tenant ones, build the tenant-prefixed ones
    for coll, names in OLD_INDEXES.items():
        for n in names:
            try:
                await db[coll].drop_index(n)
            except OperationFailure:
                pass  # already gone
    await repo.ensure_indexes()

    # 6. verify; any mismatch is a hard failure
    for c in OWNED:
        total, bad = await db[c].count_documents({}), await db[c].count_documents(NOT_STAMPED)
        assert total == report["collections"][c]["total"] and bad == 0, f"{c}: total {total}, unstamped {bad}"
        report["collections"][c] = {"total": total, "unstamped": bad}  # report the verified AFTER state (totals unchanged)
    assert await db.candidates.count_documents({"ref": {"$exists": False}}) == 0, "candidate without ref"
    return report


def _print(r: dict) -> None:
    print("DRY RUN (no changes)" if not r["applied"] else "APPLIED")
    for c, v in r["collections"].items():
        print(f"  {c:16} total={v['total']:<5} unstamped={v['unstamped']}")
    print(f"  legacy counters: {r['legacy_counters'] or 'none'}")
    if r["applied"]:
        print(f"  tenant: {r['tenant_id']}   backup: {r['backup']}")
        print(f"  admin invite token (shown once): {r['invite_token'] or '(admin already a member; none issued)'}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    p.add_argument("--tenant-name")
    p.add_argument("--admin-email")
    p.add_argument("--backup-dir")
    a = p.parse_args()
    with repo.platform():  # whole-database tool, spans tenants by design
        try:
            _print(asyncio.run(migrate(a.tenant_name, a.admin_email, a.apply, Path(a.backup_dir) if a.backup_dir else None)))
        except (ValueError, AssertionError) as e:
            sys.exit(f"ERROR: {e}")
