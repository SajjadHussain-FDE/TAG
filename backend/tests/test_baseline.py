"""Pins the app's behaviour (now behind login) so the tenancy refactor can't silently change it."""
import pytest

from app import repo
from tests.helpers import add_user, login, make_tenant


@pytest.fixture
async def acme(client):
    tid = await make_tenant("Acme", demo=True)
    await add_user(tid, "rec@acme.com")
    return tid, await login(client, "rec@acme.com")


async def test_candidate_list_enrichment(client, acme):
    rows = {c["name"]: c for c in (await client.get("/api/candidates", headers=acme[1])).json()["items"]}
    assert set(rows) == {"Priya Sharma", "Marcus Lee", "Aisha Khan"}
    assert (rows["Priya Sharma"]["docs_received"], rows["Priya Sharma"]["docs_total"]) == (1, 2)
    assert rows["Marcus Lee"]["next_interview"] and rows["Marcus Lee"]["hiring_manager"] == "Meera Patel"
    assert all("tenant_id" not in c for c in rows.values())


async def test_detail_404_create_and_status(client, acme):
    h = acme[1]
    assert (await client.get("/api/candidates/nope", headers=h)).status_code == 404
    r = await client.post("/api/candidates", headers=h, json={"name": "Zed", "email": "z@x.com", "role": "QA"})
    assert r.status_code == 201
    cid = r.json()["id"]
    assert (await client.patch(f"/api/candidates/{cid}/status", headers=h, json={"status": "screening"})).status_code == 200
    d = (await client.get(f"/api/candidates/{cid}", headers=h)).json()
    assert d["status"] == "screening" and len(d["documents"]) == 2 and d["ref"] == "c4"


async def test_agent_tools_schedule(acme):
    from app.agent import tools as t

    with repo.tenant_context(acme[0], member=("mb-any", "tenant_admin")):  # tools need a caller; an admin sees the whole tenant
        assert "Queued for approval" in await t.schedule_interview.ainvoke({"candidate": "Priya", "starts_at": "2027-01-05T10:00"})
        assert "Queued for approval" in await t.reschedule_interview.ainvoke({"candidate": "Marcus", "new_starts_at": "2027-01-06T11:00"})
