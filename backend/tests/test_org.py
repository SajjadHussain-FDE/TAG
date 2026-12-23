"""Org structure + scoped visibility. One tenant (scoped policy) with every relationship that matters:
adm (admin) / mgr manages r1 by a reporting line / mgr2 leads team T containing r2 / r3 is independent / one unassigned candidate."""
import pytest

from app import repo
from app.agent import tools
from app.db import new_id, now
from tests.helpers import add_user, login, make_tenant, snapshot

WHO = ["adm", "mgr", "mgr2", "r1", "r2", "r3"]
ROLE = {"adm": "tenant_admin", "mgr": "manager", "mgr2": "manager", "r1": "recruiter", "r2": "recruiter", "r3": "recruiter"}
# candidate -> who owns it
OWN = {"c_adm": "adm", "c_mgr": "mgr", "c_r1": "r1", "c_r2": "r2", "c_r3": "r3", "c_pool": None}


@pytest.fixture
async def w(client):
    t = await make_tenant("A", scoped=True)
    u = {k: await add_user(t, f"{k}@a.com", ROLE[k]) for k in WHO}
    H = {k: await login(client, f"{k}@a.com") for k in WHO}
    mid = {k: u[k]["membership_id"] for k in WHO}
    cid = {}
    with repo.tenant_context(t):
        for name, owner in OWN.items():
            cid[name] = await new_id("c")
            await repo.insert("candidates", {"_id": cid[name], "name": name, "email": f"{name}@x.com", "role": f"role-{name}", "status": "applied",
                                             "owner_member_id": mid[owner] if owner else None, "created_at": now()})
            await repo.insert("messages", {"_id": await new_id("m"), "candidate_id": cid[name], "direction": "out", "subject": f"S-{name}", "body": "b", "created_at": now()})
            await repo.insert("interviews", {"_id": await new_id("i"), "candidate_id": cid[name], "starts_at": "2031-01-01T10:00", "status": "scheduled"})
    a = H["adm"]
    assert (await client.put(f"/api/org/members/{mid['r1']}/reporting", headers=a, json={"manager_ids": [mid["mgr"]]})).status_code == 200
    team = (await client.post("/api/org/teams", headers=a, json={"name": "T"})).json()["id"]
    for k, role in (("mgr2", "lead"), ("r2", "member")):
        assert (await client.put(f"/api/org/teams/{team}/members/{mid[k]}", headers=a, json={"team_role": role})).status_code == 200
    return {"t": t, "H": H, "mid": mid, "u": u, "cid": cid, "team": team}


def names(r):
    return {c["name"] for c in r.json()["items"]}


SEES = {  # who sees which candidates (admin: all; assigners also the unassigned pool; others only what's in their scope)
    "adm": set(OWN), "mgr": {"c_mgr", "c_r1", "c_pool"}, "mgr2": {"c_r2", "c_pool"},
    "r1": {"c_r1"}, "r2": {"c_r2"}, "r3": {"c_r3"},
}


async def test_scope_matrix_lists_detail_and_children(client, w):
    for who, seen in SEES.items():
        h = w["H"][who]
        r = await client.get("/api/candidates", headers=h)
        assert names(r) == seen and r.json()["total"] == len(seen), who
        assert set((await client.get("/api/candidates/roles", headers=h)).json()) == {f"role-{n}" for n in seen}, who
        subj = {m["subject"] for m in (await client.get("/api/messages", headers=h)).json()["items"]}
        assert subj == {f"S-{n}" for n in seen}, who
        assert (await client.get("/api/interviews", headers=h)).json()["total"] == len(seen), who
        for name, cid in w["cid"].items():
            want = 200 if name in seen else 404  # out of scope is 404, never 403
            assert (await client.get(f"/api/candidates/{cid}", headers=h)).status_code == want, (who, name)
            assert (await client.patch(f"/api/candidates/{cid}/status", headers=h, json={"status": "screening"})).status_code == (200 if name in seen else 404), (who, name)


async def test_candidate_reply_respects_scope(client, w):
    h = w["H"]["r1"]
    assert (await client.post("/api/agent/candidate-reply", headers=h, json={"candidate_id": w["cid"]["c_r3"], "message": "hi"})).status_code == 404
    assert (await client.post("/api/agent/candidate-reply", headers=h, json={"candidate_id": w["cid"]["c_r1"], "message": "hi"})).status_code != 404  # agent unconfigured in tests: 503
    with repo.tenant_context(w["t"]):
        assert await repo.count("messages", {"candidate_id": w["cid"]["c_r3"], "direction": "in"}) == 0


async def test_children_of_out_of_scope_candidates_are_unreachable(client, w):
    with repo.tenant_context(w["t"]):
        d, o = await new_id("d"), await new_id("o")
        await repo.insert("documents", {"_id": d, "candidate_id": w["cid"]["c_r3"], "name": "Resume", "received": False})
        await repo.insert("onboarding", {"_id": o, "candidate_id": w["cid"]["c_r3"], "title": "x", "done": False})
    h = w["H"]["r1"]
    assert (await client.patch(f"/api/documents/{d}", headers=h, json={"received": True})).status_code == 404
    assert (await client.patch(f"/api/onboarding/{o}", headers=h, json={"done": True})).status_code == 404
    assert (await client.patch(f"/api/documents/{d}", headers=w["H"]["r3"], json={"received": True})).status_code == 200


async def test_creator_owns_new_candidate(client, w):
    h = w["H"]["r3"]
    cid = (await client.post("/api/candidates", headers=h, json={"name": "New", "email": "n@x.com", "role": "QA"})).json()["id"]
    assert "New" in names(await client.get("/api/candidates", headers=h))
    assert "New" not in names(await client.get("/api/candidates", headers=w["H"]["r1"]))
    assert (await client.get(f"/api/candidates/{cid}", headers=w["H"]["mgr"])).status_code == 404  # not in mgr's scope
    assert "New" in names(await client.get("/api/candidates", headers=w["H"]["adm"]))


async def test_manager_assignment_checks_candidate_and_assignee(client, w):
    H, mid, cid = w["H"], w["mid"], w["cid"]
    m = H["mgr"]
    assert (await client.post(f"/api/candidates/{cid['c_r3']}/assign", headers=m, json={"member_id": mid["r1"]})).status_code == 404  # candidate out of scope
    assert (await client.post(f"/api/candidates/{cid['c_r1']}/assign", headers=m, json={"member_id": mid["r3"]})).status_code == 404  # assignee out of scope
    assert (await client.post(f"/api/candidates/{cid['c_r1']}/assign", headers=H["r1"], json={"member_id": mid["r1"]})).status_code == 403  # recruiters can't assign
    assert (await client.post(f"/api/candidates/{cid['c_pool']}/assign", headers=m, json={"member_id": mid["r1"]})).status_code == 200
    r = await client.post("/api/candidates/bulk-assign", headers=m, json={"candidate_ids": list(cid.values()), "member_id": mid["mgr"]})
    assert r.json() == {"assigned": 3}  # c_mgr, c_r1 and c_pool (now r1's); never c_adm/c_r2/c_r3
    owners = {c["name"]: c["owner_member_id"] for c in await _cands(w)}
    assert owners["c_r3"] == mid["r3"] and owners["c_r2"] == mid["r2"] and owners["c_adm"] == mid["adm"]
    with repo.tenant_context(w["t"]):
        assert await repo.count("assignments", {"entity_id": cid["c_pool"]}) == 2  # history keeps every handover


async def _cands(w):
    with repo.tenant_context(w["t"]):
        return await repo.find("candidates")


async def test_roles_and_reporting_are_independent(client, w):
    a, mid = w["H"]["adm"], w["mid"]
    # demote the manager: reporting rows stay, but their scope shrinks to themselves
    assert (await client.patch(f"/api/admin/members/{mid['mgr']}", headers=a, json={"role": "recruiter"})).status_code == 200
    assert names(await client.get("/api/candidates", headers=w["H"]["mgr"])) == {"c_mgr"}
    assert (await client.patch(f"/api/admin/members/{mid['mgr']}", headers=a, json={"role": "manager"})).status_code == 200
    assert names(await client.get("/api/candidates", headers=w["H"]["mgr"])) == SEES["mgr"]  # re-promoting restores it
    # a recruiter with reports gets nothing extra
    assert (await client.put(f"/api/org/members/{mid['r3']}/reporting", headers=a, json={"manager_ids": [mid["r1"]]})).status_code == 200
    assert names(await client.get("/api/candidates", headers=w["H"]["r1"])) == {"c_r1"}
    # a deactivated report drops out of the manager's scope; reactivation restores it
    await client.post(f"/api/admin/members/{mid['r1']}/deactivate", headers=a)
    assert "c_r1" not in names(await client.get("/api/candidates", headers=w["H"]["mgr"]))
    await client.post(f"/api/admin/members/{mid['r1']}/reactivate", headers=a)
    assert "c_r1" in names(await client.get("/api/candidates", headers=w["H"]["mgr"]))


async def test_structure_rules(client, w):
    a, mid = w["H"]["adm"], w["mid"]
    put = lambda m, ids, h=a: client.put(f"/api/org/members/{mid[m]}/reporting", headers=h, json={"manager_ids": [mid[i] for i in ids]})
    assert (await put("r1", ["r1"])).status_code == 422  # self
    assert (await put("mgr", ["r1"])).status_code == 409  # r1 already reports to mgr: loop
    assert (await put("r3", ["mgr", "mgr2"])).status_code == 200  # several managers
    assert names(await client.get("/api/candidates", headers=w["H"]["mgr2"])) == SEES["mgr2"] | {"c_r3"}
    assert (await put("r3", [])).status_code == 200  # reports to nobody again
    assert (await put("r3", ["r2"], w["H"]["mgr"])).status_code == 403  # only admins restructure
    tree = (await client.get("/api/org/tree", headers=a)).json()
    assert [t["name"] for t in tree["teams"]] == ["T"] and {(r["member_id"], r["manager_id"]) for r in tree["reporting"]} == {(mid["r1"], mid["mgr"])}
    assert (await client.get("/api/org/tree", headers=w["H"]["r3"])).json() == {"teams": [], "reporting": []}  # nothing visible to an independent recruiter
    assert (await client.patch(f"/api/org/teams/{w['team']}", headers=a, json={"status": "archived"})).status_code == 200
    assert names(await client.get("/api/candidates", headers=w["H"]["mgr2"])) == {"c_pool"}  # an archived team grants no scope
    assert (await client.put(f"/api/org/teams/{w['team']}/members/{mid['r3']}", headers=a, json={})).status_code == 409
    # only active members can be made Manager
    inv = await client.post("/api/admin/members/invite", headers=a, json={"email": "inv@a.com"})
    assert (await client.patch(f"/api/admin/members/{inv.json()['id']}", headers=a, json={"role": "manager"})).status_code == 409


async def test_restructuring_never_touches_history(client, w):
    a, mid = w["H"]["adm"], w["mid"]
    with repo.tenant_context(w["t"]):
        await repo.insert("jobs", {"_id": await new_id("j"), "title": "J", "status": "open", "owner_member_id": mid["mgr"], "created_at": now()})
    before = await snapshot(w["t"])
    await client.put(f"/api/org/members/{mid['r1']}/reporting", headers=a, json={"manager_ids": []})
    await client.delete(f"/api/org/teams/{w['team']}/members/{mid['r2']}", headers=a)
    await client.patch(f"/api/org/teams/{w['team']}", headers=a, json={"status": "archived"})
    assert await snapshot(w["t"]) == before
    with repo.tenant_context(w["t"]):  # structure rows are ended, not deleted
        assert await repo.count("reporting_lines") == 1 and await repo.count("reporting_lines", {"active": True}) == 0
        assert await repo.count("team_members") == 2 and await repo.count("team_members", {"active": True}) == 1
        assert (await repo.find("jobs"))[0]["owner_member_id"] == mid["mgr"]


async def test_hard_remove_returns_work_to_the_pool(client, w):
    a, mid = w["H"]["adm"], w["mid"]
    assert (await client.delete(f"/api/admin/members/{mid['r1']}", headers=a)).status_code == 200
    owners = {c["name"]: c["owner_member_id"] for c in await _cands(w)}
    assert owners["c_r1"] is None
    with repo.tenant_context(w["t"]):
        h = await repo.find("assignments", {"entity_id": w["cid"]["c_r1"]})
        assert h and h[-1]["assignee_member_id"] is None and h[-1]["assigned_by_user_id"] == w["u"]["adm"]["user_id"]
        assert await repo.count("reporting_lines", {"active": True}) == 0
    assert "c_r1" in names(await client.get("/api/candidates", headers=w["H"]["mgr"]))  # now in the pool, which a manager can triage


async def test_agent_tools_see_only_the_callers_scope(w):
    async def ask(who, tool, args):
        with repo.tenant_context(w["t"], actor=w["u"][who]["user_id"], member=(w["mid"][who], ROLE[who])):
            return await getattr(tools, tool).ainvoke(args)

    out = await ask("r1", "list_candidates", {})
    assert "c_r1" in out and not any(n in out for n in ("c_r2", "c_r3", "c_mgr", "c_pool"))
    for target in ("c_r3", w["cid"]["c_r3"]):
        assert (await ask("r1", "get_candidate", {"candidate": target})).startswith("Error:")
        assert (await ask("r1", "update_candidate_status", {"candidate": target, "status": "rejected"})).startswith("Error:")
    assert "c_r3" in await ask("r3", "list_candidates", {}) and "c_pool" in await ask("mgr", "list_candidates", {})
    assert {c["name"]: c["status"] for c in await _cands(w)}["c_r3"] == "applied"


async def test_jobs_distribution_and_updates(client, w):
    H, mid, a = w["H"], w["mid"], w["H"]["adm"]
    assert (await client.post("/api/jobs", headers=H["r1"], json={"title": "x"})).status_code == 403
    jid = (await client.post("/api/jobs", headers=H["mgr"], json={"title": "Backend", "jd_text": "JD", "client_name": "Acme"})).json()["id"]
    assert (await client.get(f"/api/jobs/{jid}", headers=H["r1"])).status_code == 404  # not distributed yet
    # mgr may hand it to r1 (a report) but not to r3, and may not use a team they aren't on
    assert (await client.post(f"/api/jobs/{jid}/distribute", headers=H["mgr"], json={"member_ids": [mid["r3"]]})).status_code == 404
    assert (await client.post(f"/api/jobs/{jid}/distribute", headers=H["mgr"], json={"team_ids": [w["team"]]})).status_code == 404
    assert (await client.post(f"/api/jobs/{jid}/distribute", headers=H["mgr"], json={"member_ids": [mid["r1"]]})).json() == {"distributed": 1}
    assert (await client.post(f"/api/jobs/{jid}/updates", headers=H["mgr"], json={"text": "Client wants Python"})).status_code == 201
    d = (await client.get(f"/api/jobs/{jid}", headers=H["r1"])).json()
    assert d["title"] == "Backend" and [u["text"] for u in d["updates"]] == ["Client wants Python"]
    assert (await client.patch(f"/api/jobs/{jid}", headers=H["r1"], json={"status": "closed"})).status_code == 403
    assert (await client.get(f"/api/jobs/{jid}", headers=H["r3"])).status_code == 404 and (await client.get("/api/jobs", headers=H["r3"])).json()["total"] == 0
    # admin distributes to a team: its members see the job; nobody else does
    assert (await client.post(f"/api/jobs/{jid}/distribute", headers=a, json={"team_ids": [w["team"]]})).status_code == 200
    assert (await client.get(f"/api/jobs/{jid}", headers=H["r2"])).status_code == 200
    assert (await client.get("/api/jobs", headers=H["mgr2"])).json()["total"] == 1
    assert (await client.patch(f"/api/jobs/{jid}", headers=H["mgr2"], json={"status": "closed"})).status_code == 404  # sees it, doesn't own it
    assert (await client.patch(f"/api/jobs/{jid}", headers=H["mgr"], json={"status": "closed"})).status_code == 200


async def test_workload_is_scoped_and_needs_a_capability(client, w):
    assert (await client.get("/api/org/workload", headers=w["H"]["r1"])).status_code == 403
    adm = (await client.get("/api/org/workload", headers=w["H"]["adm"])).json()
    assert {m["name"] for m in adm["members"]} == set(WHO) and adm["unassigned"] == {"applied": 1}
    assert {m["member_id"]: m["candidates"] for m in adm["members"]}[w["mid"]["r1"]] == {"applied": 1}
    mg = (await client.get("/api/org/workload", headers=w["H"]["mgr"])).json()
    assert {m["member_id"] for m in mg["members"]} == {w["mid"]["mgr"], w["mid"]["r1"]}


async def test_policy_open_removes_the_restriction_and_only_admins_set_it(client, w):
    assert (await client.put("/api/org/settings", headers=w["H"]["mgr"], json={"visibility_policy": "open"})).status_code == 403
    assert (await client.put("/api/org/settings", headers=w["H"]["adm"], json={"visibility_policy": "open"})).status_code == 200
    assert names(await client.get("/api/candidates", headers=w["H"]["r3"])) == set(OWN)
    assert (await client.get("/api/org/settings", headers=w["H"]["r3"])).json() == {"visibility_policy": "open"}


async def test_other_tenants_ids_are_not_found(client, w):
    b = await make_tenant("B", scoped=True)
    ub = await add_user(b, "bm@b.com", "manager")
    with repo.tenant_context(b):
        tb = await new_id("tm")
        await repo.insert("teams", {"_id": tb, "name": "TB", "status": "active"})
    a, before = w["H"]["adm"], await snapshot(b)
    assert (await client.put(f"/api/org/members/{ub['membership_id']}/reporting", headers=a, json={"manager_ids": []})).status_code == 404
    assert (await client.put(f"/api/org/members/{w['mid']['r1']}/reporting", headers=a, json={"manager_ids": [ub["membership_id"]]})).status_code == 404
    assert (await client.put(f"/api/org/teams/{tb}/members/{w['mid']['r1']}", headers=a, json={})).status_code == 404
    assert (await client.put(f"/api/org/teams/{w['team']}/members/{ub['membership_id']}", headers=a, json={})).status_code == 404
    assert (await client.patch(f"/api/org/teams/{tb}", headers=a, json={"status": "archived"})).status_code == 404
    assert (await client.post(f"/api/candidates/{w['cid']['c_pool']}/assign", headers=a, json={"member_id": ub["membership_id"]})).status_code == 404
    assert (await client.post("/api/org/teams", headers=a, json={"name": "T2"})).status_code == 201
    with repo.tenant_context(b):
        assert [t["name"] for t in await repo.find("teams")] == ["TB"] and await repo.count("team_members") == 0
    assert await snapshot(b) == before


# Every data route, pinned: adding a route fails this until someone has decided how it is scoped (then add it here).
ROUTES = {
    "DELETE /api/org/teams/{tid}/members/{mid}",
    "DELETE /api/workflow/flows/{fid}",
    "GET /api/candidates",
    "GET /api/candidates/roles",
    "GET /api/candidates/{cid}",
    "GET /api/candidates/{cid}/resume",
    "GET /api/clients",
    "GET /api/dashboard",
    "GET /api/hiring-managers",
    "GET /api/interviews",
    "GET /api/jobs",
    "GET /api/jobs/{jid}",
    "GET /api/jobs/{jid}/jd-file",
    "GET /api/messages",
    "GET /api/org/people",
    "GET /api/org/settings",
    "GET /api/org/tree",
    "GET /api/org/workload",
    "GET /api/pipeline",
    "GET /api/tasks",
    "GET /api/workflow",
    "GET /api/workflow/flows",
    "PATCH /api/candidates/{cid}/status",
    "PATCH /api/clients/{cid}",
    "PATCH /api/documents/{did}",
    "PATCH /api/interviews/{iid}",
    "PATCH /api/jobs/{jid}",
    "PATCH /api/onboarding/{oid}",
    "PATCH /api/org/teams/{tid}",
    "PATCH /api/tasks/{tid}",
    "POST /api/agent/candidate-reply",
    "POST /api/agent/chat",
    "POST /api/candidates",
    "POST /api/candidates/bulk-assign",
    "POST /api/candidates/{cid}/assign",
    "POST /api/candidates/{cid}/feedback",
    "POST /api/candidates/{cid}/interviews",
    "POST /api/clients",
    "POST /api/clients/{cid}/contacts",
    "POST /api/jobs",
    "POST /api/jobs/{jid}/distribute",
    "POST /api/jobs/{jid}/updates",
    "POST /api/org/teams",
    "POST /api/tasks",
    "POST /api/workflow/flows",
    "PUT /api/candidates/{cid}/resume",
    "PUT /api/jobs/{jid}/jd-file",
    "PUT /api/org/members/{mid}/reporting",
    "PUT /api/org/settings",
    "PUT /api/org/teams/{tid}/members/{mid}",
    "PUT /api/workflow",
    "PUT /api/workflow/flows/{fid}",
    "DELETE /api/mailboxes/{mid}",
    "GET /api/ai/actions",
    "GET /api/ai/events",
    "GET /api/ai/settings",
    "GET /api/ai/templates",
    "GET /api/mailboxes",
    "GET /api/mailboxes/providers",
    "GET /api/notifications",
    "PATCH /api/mailboxes/{mid}",
    "POST /api/ai/actions/{aid}/approve",
    "POST /api/ai/actions/{aid}/reject",
    "POST /api/candidates/{cid}/analyze",
    "POST /api/candidates/{cid}/client-feedback",
    "POST /api/candidates/{cid}/outreach",
    "POST /api/candidates/{cid}/parse-resume",
    "POST /api/jobs/{jid}/parse",
    "POST /api/mailboxes/callback",
    "POST /api/mailboxes/connect/{provider}",
    "POST /api/mailboxes/{mid}/sync",
    "POST /api/notifications/read",
    "PUT /api/ai/settings",
    "PUT /api/ai/templates/{key}",
}
# Deliberately tenant-wide: /hiring-managers (client contacts, needed to create any candidate), /org/settings GET (the policy itself).


def test_every_data_route_is_accounted_for():
    from app.main import app
    got = {f"{m.upper()} {p}" for p, d in app.openapi()["paths"].items() if p.startswith("/api/") and not p.startswith(("/api/auth", "/api/admin")) for m in d}
    assert got == ROUTES


def test_agent_reads_candidates_only_through_access():
    import re
    from pathlib import Path
    for f in (Path(__file__).resolve().parent.parent / "app" / "agent").glob("*.py"):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r'repo\.(find|find_one|get|count|distinct)\("candidates"', line):  # reads; writes act on a candidate already resolved through find_candidate
                assert "access." in line or "flt" in line, f"{f.name}:{n} reads candidates without access scoping"
