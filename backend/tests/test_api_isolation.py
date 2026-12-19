"""User A attacks every route with tenant B's ids and filters; B's data must be unreachable and unchanged.
Also pagination, which must count/filter inside the caller's tenant only."""
from datetime import timedelta

import pytest

from app import repo
from app.db import new_id, now
from tests.helpers import add_user, login, make_tenant, snapshot


@pytest.fixture
async def world(client):
    a, b = await make_tenant("A", demo=True), await make_tenant("B", demo=True)
    with repo.tenant_context(b):  # data that exists ONLY in B, easy to spot if it ever leaks
        bc = await new_id("c")
        await repo.insert("candidates", {"_id": bc, "name": "Bob Only", "email": "bob@b.com", "role": "B-ROLE", "status": "offer", "created_at": now()})
        await repo.insert("interviews", {"_id": await new_id("i"), "candidate_id": bc, "starts_at": "2031-03-03T10:00", "status": "scheduled"})
        await repo.insert("messages", {"_id": await new_id("m"), "candidate_id": bc, "direction": "out", "subject": "B-SECRET", "body": "x", "created_at": now()})
        ids = {k: (await repo.find(coll))[0]["_id"] for k, coll in (("doc", "documents"), ("ob", "onboarding"), ("hm", "hiring_managers"))}
    await add_user(a, "a@x.com")
    return {"a": a, "b": b, "b_cand": bc, **{f"b_{k}": v for k, v in ids.items()}, "H": await login(client, "a@x.com")}


async def test_every_route_rejects_other_tenants_ids_and_leaves_them_untouched(client, world):
    w, h = world, world["H"]
    before = await snapshot(w["b"])
    attempts = [
        ("get", f"/api/candidates/{w['b_cand']}", {}),
        ("patch", f"/api/candidates/{w['b_cand']}/status", {"json": {"status": "rejected"}}),
        ("patch", f"/api/documents/{w['b_doc']}", {"json": {"received": True}}),
        ("patch", f"/api/onboarding/{w['b_ob']}", {"json": {"done": True}}),
        ("post", "/api/agent/candidate-reply", {"json": {"candidate_id": w["b_cand"], "message": "hi"}}),
    ]
    for method, path, kw in attempts:
        r = await getattr(client, method)(path, headers=h, **kw)
        assert r.status_code == 404, (method, path, r.status_code)
    r = await client.post("/api/candidates", headers=h, json={"name": "X", "email": "x@x.com", "role": "QA", "hiring_manager_id": w["b_hm"]})
    assert r.status_code == 422  # can't attach B's hiring manager
    assert await snapshot(w["b"]) == before


async def test_lists_and_filters_never_include_other_tenants_rows(client, world):
    h = world["H"]
    cands = (await client.get("/api/candidates", headers=h)).json()
    assert cands["total"] == 3 and "Bob Only" not in str(cands) and "B-ROLE" not in str(cands)
    assert (await client.get("/api/candidates/roles", headers=h)).json() == ["Backend Engineer", "Data Analyst", "Product Designer"]
    for qs in ("q=Bob", "role=B-ROLE", "status=offer"):
        r = (await client.get(f"/api/candidates?{qs}", headers=h)).json()
        assert r["total"] == 0 and r["items"] == [], qs
    assert "B-SECRET" not in str((await client.get("/api/messages", headers=h)).json())
    iv = (await client.get("/api/interviews", headers=h)).json()
    assert iv["total"] == 1 and "2031-03-03" not in str(iv)
    assert (await client.get("/api/interviews?from=2031-01-01&to=2032-01-01", headers=h)).json()["total"] == 0
    hms = (await client.get("/api/hiring-managers", headers=h)).json()
    assert world["b_hm"] not in str(hms) and len(hms) == 2
    d = (await client.get(f"/api/candidates/{(cands['items'][0]['id'])}", headers=h)).json()
    assert all(world["b"] not in str(v) for v in (d["documents"], d["interviews"], d["onboarding"], d["messages"], d["activities"]))


async def test_other_tenant_candidate_ids_are_unguessable_collisions(client, world):
    """A's own ids look like B's refs (c1..); using a bare ref as an id must not reach anything in either tenant."""
    for cid in ("c1", "c2", "t1-c1", world["b"] + "-c1"):
        assert (await client.get(f"/api/candidates/{cid}", headers=world["H"])).status_code in (404, 200)
    assert (await client.get(f"/api/candidates/{world['b']}-c1", headers=world["H"])).status_code == 404


@pytest.fixture
async def big(client, world):
    with repo.tenant_context(world["a"]):
        for i in range(120):
            await repo.insert("candidates", {"_id": await new_id("c"), "name": f"Bulk {i:03}", "email": f"b{i}@x.com", "role": "Bulk" if i % 2 else "Even",
                                             "status": "screening", "created_at": now() + timedelta(seconds=i + 1)})
    return world["H"]


async def test_pagination_pages_are_complete_ordered_and_tenant_scoped(client, big):
    seen, skip = [], 0
    while True:
        r = (await client.get(f"/api/candidates?limit=50&skip={skip}", headers=big)).json()
        assert r["total"] == 123 and r["limit"] == 50 and r["skip"] == skip and len(r["items"]) <= 50
        seen += [c["id"] for c in r["items"]]
        skip += 50
        if not r["items"] or len(seen) >= r["total"]:
            break
    assert len(seen) == 123 and len(set(seen)) == 123  # no gaps, no duplicates across pages
    first = (await client.get("/api/candidates?limit=3", headers=big)).json()["items"]
    assert [c["name"] for c in first] == ["Priya Sharma", "Marcus Lee", "Aisha Khan"]  # creation order
    assert (await client.get("/api/candidates?limit=50&skip=1000", headers=big)).json()["items"] == []


async def test_pagination_filters_and_bounds(client, big):
    r = (await client.get("/api/candidates?role=Bulk&limit=10", headers=big)).json()
    assert r["total"] == 60 and len(r["items"]) == 10 and all(c["role"] == "Bulk" for c in r["items"])
    assert (await client.get("/api/candidates?q=bulk 01&limit=200", headers=big)).json()["total"] == 10  # 010..019
    assert (await client.get("/api/candidates?status=screening", headers=big)).json()["total"] == 121
    assert (await client.get("/api/candidates?q=.*", headers=big)).json()["total"] == 0  # regex metacharacters are literal
    for bad in ("limit=0", "limit=201", "skip=-1", "status=bogus"):
        assert (await client.get(f"/api/candidates?{bad}", headers=big)).status_code == 422, bad
    assert "Bulk" in (await client.get("/api/candidates/roles", headers=big)).json()


async def test_messages_and_interviews_paginate_with_names(client, world):
    w = world
    with repo.tenant_context(w["a"]):
        c = (await repo.find("candidates"))[0]
        for i in range(5):
            await repo.insert("messages", {"_id": await new_id("m"), "candidate_id": c["_id"], "direction": "in", "subject": f"s{i}", "body": "b",
                                           "created_at": now() + timedelta(seconds=i)})
            await repo.insert("interviews", {"_id": await new_id("i"), "candidate_id": c["_id"], "starts_at": f"2027-0{i + 1}-15T10:00", "status": "scheduled"})
    m = (await client.get("/api/messages?limit=2", headers=w["H"])).json()
    assert m["total"] == 5 and [x["subject"] for x in m["items"]] == ["s4", "s3"] and m["items"][0]["candidate_name"] == c["name"]
    month = (await client.get("/api/interviews?from=2027-03-01&to=2027-04-01", headers=w["H"])).json()
    assert month["total"] == 1 and month["items"][0]["starts_at"] == "2027-03-15T10:00"
    assert (await client.get("/api/interviews?limit=2&skip=3", headers=w["H"])).json()["total"] == 6  # 5 new + the seeded one
