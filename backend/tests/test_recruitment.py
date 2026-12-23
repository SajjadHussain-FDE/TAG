"""The recruitment workflow end to end: configurable stages, clients + JDs (with files), sourcing a candidate against a JD,
client feedback / interviews / tasks, pipeline + dashboard, and tenant isolation of every new record.
World: adm (admin), mgr (manager, owns the job; r1 reports to them), r1, r3 (recruiters; r3 is OUTSIDE mgr's reporting tree), r2 (no job)."""
from datetime import datetime, timedelta

import pytest

from app import repo, tenancy
from tests.helpers import add_user, login, make_tenant

WHO = ["adm", "mgr", "r1", "r2", "r3"]
ROLE = {"adm": "tenant_admin", "mgr": "manager", "r1": "recruiter", "r2": "recruiter", "r3": "recruiter"}
PDF = b"%PDF-1.4 fake resume"


def when(days: float) -> str:
    return (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


@pytest.fixture
async def w(client):
    t = await make_tenant("A", scoped=True)
    u = {k: await add_user(t, f"{k}@a.com", ROLE[k]) for k in WHO}
    H = {k: await login(client, f"{k}@a.com") for k in WHO}
    mid = {k: u[k]["membership_id"] for k in WHO}
    assert (await client.put(f"/api/org/members/{mid['r1']}/reporting", headers=H["adm"], json={"manager_ids": [mid["mgr"]]})).status_code == 200
    cl = (await client.post("/api/clients", headers=H["mgr"], json={"name": "Acme Corp", "industry": "Retail"})).json()["id"]
    contact = (await client.post(f"/api/clients/{cl}/contacts", headers=H["mgr"], json={"name": "Dana Client", "email": "dana@acme.com"})).json()["id"]
    job = (await client.post("/api/jobs", headers=H["mgr"], json={"title": "Backend Engineer", "jd_text": "Python", "client_id": cl, "client_contact_id": contact})).json()
    # mgr shares it with r1 (their report); the admin shares it with r3 (outside mgr's tree, so only an admin may)
    assert (await client.post(f"/api/jobs/{job['id']}/distribute", headers=H["mgr"], json={"member_ids": [mid["r1"]]})).status_code == 200
    assert (await client.post(f"/api/jobs/{job['id']}/distribute", headers=H["adm"], json={"member_ids": [mid["r3"]]})).status_code == 200
    return {"t": t, "H": H, "mid": mid, "u": u, "client": cl, "contact": contact, "job": job["id"]}


async def add_cand(client, w, who, email, **kw):
    r = await client.post("/api/candidates", headers=w["H"][who], json={"name": email.split("@")[0], "email": email, "job_id": w["job"], **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------- workflow ----------

async def test_workflow_is_editable_and_free_moving(client, w):
    H = w["H"]
    stages = (await client.get("/api/workflow", headers=H["r1"])).json()["stages"]
    assert [s["key"] for s in stages][:3] == ["applied", "screening", "submitted"] and stages[-1]["kind"] == "lost"
    cid = await add_cand(client, w, "r3", "wf@x.com")
    assert (await client.put("/api/workflow", headers=H["mgr"], json={"stages": stages})).status_code == 403  # admins only
    new = [*stages[:2], {"key": "assessment", "label": "Assessment", "kind": "active"}, *stages[2:]]
    new[0] = {**new[0], "label": "New lead"}
    assert (await client.put("/api/workflow", headers=H["adm"], json={"stages": new})).status_code == 200
    got = (await client.get("/api/workflow", headers=H["r3"])).json()["stages"]
    assert got[0]["label"] == "New lead" and got[2]["key"] == "assessment"
    # any stage to any stage, logged with from/to; unknown stages refused
    assert (await client.patch(f"/api/candidates/{cid}/status", headers=H["r3"], json={"status": "offer"})).status_code == 200
    assert (await client.patch(f"/api/candidates/{cid}/status", headers=H["r3"], json={"status": "nope"})).status_code == 422
    acts = (await client.get(f"/api/candidates/{cid}", headers=H["r3"])).json()["activities"]
    assert any(a["type"] == "stage" and a["meta"] == {"from": "applied", "to": "offer"} for a in acts)
    # a stage in use can't be removed; an unused one can
    without_offer = [s for s in new if s["key"] != "offer"]
    r = await client.put("/api/workflow", headers=H["adm"], json={"stages": without_offer})
    assert r.status_code == 409 and "offer" in r.text
    assert (await client.put("/api/workflow", headers=H["adm"], json={"stages": [s for s in new if s["key"] != "approved"]})).status_code == 200
    for bad in ([{"key": "a", "label": "A", "kind": "active"}, {"key": "b", "label": "B", "kind": "won"}],  # no lost stage
                [{"key": "a", "label": "A", "kind": "active"}, {"key": "a", "label": "B", "kind": "lost"}, {"key": "w", "label": "W", "kind": "won"}],  # duplicate key
                [{"key": "Bad Key", "label": "A", "kind": "active"}, {"key": "b", "label": "B", "kind": "won"}, {"key": "c", "label": "C", "kind": "lost"}],
                [{"key": "w", "label": "W", "kind": "won"}, {"key": "a", "label": "A", "kind": "active"}, {"key": "c", "label": "C", "kind": "lost"}]):  # first not active
        assert (await client.put("/api/workflow", headers=H["adm"], json={"stages": bad})).status_code == 422
    assert (await client.get("/api/candidates?status=approved", headers=H["adm"])).status_code == 422  # removed stage is unknown now
    pipe = (await client.get("/api/pipeline", headers=H["adm"])).json()
    assert [s["key"] for s in pipe["stages"]] == [s["key"] for s in new if s["key"] != "approved"]  # the board follows the tenant's order


async def test_reusable_flows_per_client_and_per_job(client, w):
    H = w["H"]
    S = lambda *ks: [{"key": k, "label": k.title(), "kind": "active"} for k in ks[:-2]] + [{"key": ks[-2], "label": "Joined", "kind": "won"}, {"key": ks[-1], "label": "Out", "kind": "lost"}]
    assert (await client.post("/api/workflow/flows", headers=H["r1"], json={"name": "F", "stages": S("a", "b", "w", "l")})).status_code == 403  # managers+ only
    fast = (await client.post("/api/workflow/flows", headers=H["mgr"], json={"name": "Fast", "stages": S("intake", "offer", "won", "lost")})).json()["id"]
    assert (await client.post("/api/workflow/flows", headers=H["mgr"], json={"name": "Bad", "stages": S("a", "a", "w", "l")})).status_code == 422
    # a client's default flow is inherited by its new jobs; an explicit flow on the job overrides it
    assert (await client.patch(f"/api/clients/{w['client']}", headers=H["mgr"], json={"default_flow_id": fast})).status_code == 200
    assert (await client.patch(f"/api/clients/{w['client']}", headers=H["mgr"], json={"default_flow_id": "nope"})).status_code == 422
    inherits = (await client.post("/api/jobs", headers=H["mgr"], json={"title": "Fast job", "client_id": w["client"]})).json()
    assert inherits["flow_id"] == fast
    other = (await client.post("/api/jobs", headers=H["mgr"], json={"title": "Std job", "client_id": w["client"], "flow_id": "default"})).json()
    assert other["flow_id"] is None
    # each candidate starts at, and may only move within, its own job's flow
    c1 = (await client.post("/api/candidates", headers=H["mgr"], json={"name": "F", "email": "f@x.com", "job_id": inherits["id"]})).json()
    c2 = (await client.post("/api/candidates", headers=H["mgr"], json={"name": "S", "email": "s@x.com", "job_id": other["id"]})).json()
    assert (c1["status"], c2["status"]) == ("intake", "applied")
    assert (await client.patch(f"/api/candidates/{c1['id']}/status", headers=H["mgr"], json={"status": "offer"})).status_code == 200
    assert (await client.patch(f"/api/candidates/{c1['id']}/status", headers=H["mgr"], json={"status": "screening"})).status_code == 422
    assert (await client.patch(f"/api/candidates/{c2['id']}/status", headers=H["mgr"], json={"status": "offer"})).status_code == 200  # 'offer' exists in both
    board = (await client.get(f"/api/pipeline?job_id={inherits['id']}", headers=H["mgr"])).json()
    assert [x["key"] for x in board["stages"]] == ["intake", "offer", "won", "lost"] and board["total"] == 1
    assert {"intake", "screening"} <= {x["key"] for x in (await client.get("/api/pipeline", headers=H["mgr"])).json()["stages"]}  # no job: every flow's stages
    # the dashboard tracks applicants with their position in their own job's flow, and lists the week's interviews
    assert (await client.post(f"/api/candidates/{c1['id']}/interviews", headers=H["mgr"], json={"starts_at": when(1), "round": "Tech", "mode": "video", "interviewer": "X"})).status_code == 201
    dash = (await client.get("/api/dashboard", headers=H["mgr"])).json()
    ap = {x["id"]: x for x in dash["applicants"]}
    assert (ap[c1["id"]]["stage_label"], ap[c1["id"]]["step"], ap[c1["id"]]["steps"]) == ("Offer", 2, 3)  # intake, offer + the final Joined step
    assert ap[c2["id"]]["steps"] == 9 and dash["interviews"]["upcoming"] == 1 and dash["interviews"]["week"][0]["candidate_name"] == "F"
    assert next(j for j in dash["jobs"] if j["id"] == inherits["id"])["interviews"] == 1
    # in use: a stage with candidates can't be removed; a flow in use can't be deleted
    assert (await client.put(f"/api/workflow/flows/{fast}", headers=H["mgr"], json={"name": "Fast", "stages": S("intake", "won", "lost")})).status_code == 409
    assert (await client.delete(f"/api/workflow/flows/{fast}", headers=H["mgr"])).status_code == 409
    # switching a job's flow needs every stranded candidate mapped to a stage of the new flow
    assert (await client.patch(f"/api/candidates/{c1['id']}/status", headers=H["mgr"], json={"status": "intake"})).status_code == 200  # 'intake' is not in the default flow
    r = await client.patch(f"/api/jobs/{inherits['id']}", headers=H["mgr"], json={"flow_id": "default"})
    assert r.status_code == 409 and r.json()["detail"]["stale"] == {"intake": 1}
    r = await client.patch(f"/api/jobs/{inherits['id']}", headers=H["mgr"], json={"flow_id": "default", "remap": {"intake": "applied"}})
    assert r.status_code == 200
    assert (await client.get(f"/api/candidates/{c1['id']}", headers=H["mgr"])).json()["status"] == "applied"
    flows = {f["id"]: f for f in (await client.get("/api/workflow/flows", headers=H["r1"])).json()}
    assert flows[fast]["jobs"] == 0 and flows[fast]["clients"] == 1 and flows["default"]["jobs"] == 3
    assert (await client.patch(f"/api/clients/{w['client']}", headers=H["mgr"], json={"default_flow_id": "default"})).status_code == 200
    assert (await client.delete(f"/api/workflow/flows/{fast}", headers=H["mgr"])).status_code == 200


# ---------- clients, jobs, files ----------

async def test_clients_are_managers_only_and_names_stay_in_step(client, w):
    H = w["H"]
    for who in ("r1", "r3"):
        assert (await client.get("/api/clients", headers=H[who])).status_code == 403
        assert (await client.post("/api/clients", headers=H[who], json={"name": "X"})).status_code == 403
    assert (await client.post("/api/clients", headers=H["mgr"], json={"name": "acme corp"})).status_code == 409  # case-insensitive duplicate
    assert (await client.post(f"/api/clients/{w['client']}/contacts", headers=H["mgr"], json={"name": "N", "email": "nope"})).status_code == 422
    row = (await client.get("/api/clients", headers=H["mgr"])).json()[0]
    assert row["name"] == "Acme Corp" and row["jobs"] == 1 and [c["name"] for c in row["contacts"]] == ["Dana Client"]
    other = (await client.post("/api/clients", headers=H["mgr"], json={"name": "Other"})).json()["id"]
    assert (await client.post("/api/jobs", headers=H["mgr"], json={"title": "T", "client_id": other, "client_contact_id": w["contact"]})).status_code == 422  # contact belongs to another client
    assert (await client.post("/api/jobs", headers=H["mgr"], json={"title": "T", "client_id": "nope"})).status_code == 422
    assert (await client.patch(f"/api/clients/{w['client']}", headers=H["mgr"], json={"name": "Acme Ltd"})).status_code == 200
    assert (await client.get(f"/api/jobs/{w['job']}", headers=H["r3"])).json()["client_name"] == "Acme Ltd"  # recruiters see the client name on their jobs


async def test_jd_file_upload_download_and_limits(client, w):
    H, jid = w["H"], w["job"]
    url = f"/api/jobs/{jid}/jd-file"
    assert (await client.put(f"{url}?filename=jd.pdf", headers=H["r1"], content=PDF)).status_code == 403  # recruiters can't upload
    assert (await client.put(f"{url}?filename=jd.pdf", headers=H["mgr"], content=PDF)).status_code == 200
    r = await client.get(url, headers=H["r1"])
    assert r.status_code == 200 and r.content == PDF and r.headers["x-content-type-options"] == "nosniff" and "attachment" in r.headers["content-disposition"]
    assert (await client.get(url, headers=H["r2"])).status_code == 404  # the file is exactly as visible as the job
    assert (await client.put(f"{url}?filename=jd.exe", headers=H["mgr"], content=PDF)).status_code == 415
    assert (await client.put(f"{url}?filename=jd.pdf", headers=H["mgr"], content=b"")).status_code == 422
    assert (await client.put(f"{url}?filename=jd.pdf", headers=H["mgr"], content=b"x" * (10 * 1024 * 1024 + 1))).status_code == 413
    with repo.tenant_context(w["t"]):
        old = (await repo.get("jobs", jid))["jd_file_id"]
    assert (await client.put(f"{url}?filename=../../v2.pdf", headers=H["mgr"], content=b"%PDF new")).status_code == 200
    assert (await client.get(url, headers=H["mgr"])).content == b"%PDF new"
    with repo.tenant_context(w["t"]):
        assert await repo.read_file(old) is None  # the replaced file is gone
        assert (await repo.get("jobs", jid))["jd_file_id"] != old
    assert 'filename="v2.pdf"' in (await client.get(url, headers=H["mgr"])).headers["content-disposition"]  # path parts are stripped


# ---------- sourcing a candidate against a JD ----------

async def test_recruiter_sources_against_a_shared_jd_only(client, w):
    H = w["H"]
    r = await client.post("/api/candidates", headers=H["r2"], json={"name": "N", "email": "n@x.com", "job_id": w["job"]})
    assert r.status_code == 422  # r2 was not given this JD
    assert (await client.post("/api/candidates", headers=H["r3"], json={"name": "N", "email": "bad"})).status_code == 422
    assert (await client.post("/api/candidates", headers=H["r3"], json={"name": "N", "email": "n@x.com"})).status_code == 422  # needs a job or a role
    cid = await add_cand(client, w, "r3", "Sam@X.com", phone="123", current_company="Foo", experience_years=4.5, source="Naukri")
    c = (await client.get(f"/api/candidates/{cid}", headers=H["r3"])).json()
    assert (c["role"], c["status"], c["email"], c["source"], c["experience_years"]) == ("Backend Engineer", "applied", "sam@x.com", "Naukri", 4.5)
    assert c["hiring_manager_id"] == w["contact"] and c["job"]["title"] == "Backend Engineer" and c["owner_member_id"] == w["mid"]["r3"]
    assert any(a["type"] == "assign" for a in c["activities"])
    row = (await client.get(f"/api/candidates?job_id={w['job']}", headers=H["r3"])).json()["items"][0]
    assert (row["job_title"], row["client_name"]) == ("Backend Engineer", "Acme Corp")
    # one candidate = one role: the same person can't be added twice, and the message doesn't help others find them
    assert (await client.post("/api/candidates", headers=H["r3"], json={"name": "S", "email": "sam@x.com", "job_id": w["job"]})).json()["detail"] == "That candidate already exists"
    r = await client.post("/api/candidates", headers=H["r1"], json={"name": "S", "email": "SAM@x.com", "job_id": w["job"]})
    assert r.status_code == 409 and "ask your manager" in r.json()["detail"]
    # who sees them: the sourcer, the manager who owns the JD (even though r3 is outside their tree), the admin; nobody else
    for who, sees in (("r3", True), ("mgr", True), ("adm", True), ("r1", False), ("r2", False)):
        assert ((await client.get(f"/api/candidates/{cid}", headers=H[who])).status_code == 200) is sees, who
    assert (await client.patch(f"/api/candidates/{cid}/status", headers=H["mgr"], json={"status": "submitted"})).status_code == 200  # the manager runs client submission


async def test_resume_upload_is_as_visible_as_the_candidate(client, w):
    H = w["H"]
    cid = await add_cand(client, w, "r3", "cv@x.com")
    url = f"/api/candidates/{cid}/resume"
    assert (await client.get(url, headers=H["r3"])).status_code == 404  # none yet
    assert (await client.put(f"{url}?filename=cv.docx", headers=H["r1"], content=PDF)).status_code == 404  # out of scope
    assert (await client.put(f"{url}?filename=cv.pdf", headers=H["r3"], content=PDF)).status_code == 200
    assert (await client.put(f"{url}?filename=cv.sh", headers=H["r3"], content=PDF)).status_code == 415
    for who, code in (("r3", 200), ("mgr", 200), ("adm", 200), ("r1", 404), ("r2", 404)):
        assert (await client.get(url, headers=H[who])).status_code == code, who
    assert (await client.get(url, headers=H["mgr"])).content == PDF


# ---------- feedback, interviews, tasks ----------

async def test_feedback_and_interview_records(client, w):
    H = w["H"]
    cid = await add_cand(client, w, "r3", "rec@x.com")
    assert (await client.post(f"/api/candidates/{cid}/feedback", headers=H["r1"], json={"text": "hi"})).status_code == 404
    assert (await client.post(f"/api/candidates/{cid}/feedback", headers=H["mgr"], json={"text": " "})).status_code == 422
    assert (await client.post(f"/api/candidates/{cid}/feedback", headers=H["mgr"], json={"text": "Client likes the profile", "decision": "approved"})).status_code == 201
    assert (await client.post(f"/api/candidates/{cid}/feedback", headers=H["mgr"], json={"text": "x", "decision": "maybe"})).status_code == 422
    assert (await client.post(f"/api/candidates/{cid}/interviews", headers=H["r1"], json={"starts_at": when(1)})).status_code == 404
    assert (await client.post(f"/api/candidates/{cid}/interviews", headers=H["r3"], json={"starts_at": "soon"})).status_code == 422
    iid = (await client.post(f"/api/candidates/{cid}/interviews", headers=H["r3"], json={"starts_at": when(-1), "round": "Technical", "mode": "onsite", "interviewer": "Priya"})).json()["id"]
    assert (await client.patch(f"/api/interviews/{iid}", headers=H["r1"], json={"status": "completed"})).status_code == 404
    assert (await client.patch(f"/api/interviews/{iid}", headers=H["r3"], json={"status": "completed", "result": "pass", "feedback": "Strong"})).status_code == 200
    assert (await client.patch(f"/api/interviews/{iid}", headers=H["r3"], json={"result": "great"})).status_code == 422
    d = (await client.get(f"/api/candidates/{cid}", headers=H["r3"])).json()
    iv = d["interviews"][0]
    assert (iv["round"], iv["mode"], iv["status"], iv["result"], iv["feedback"], iv["interviewer"]) == ("Technical", "onsite", "completed", "pass", "Strong", "Priya")
    kinds = [a["type"] for a in d["activities"]]
    assert kinds.count("feedback") == 1 and kinds.count("interview") == 2  # scheduled + the update; client feedback is its own kind
    fb = next(a for a in d["activities"] if a["type"] == "feedback")
    assert fb["meta"] == {"decision": "approved"} and fb["actor_id"] == w["u"]["mgr"]["user_id"]  # who said what, kept in the history


async def test_tasks_follow_scope_and_feed_the_history(client, w):
    H, mid = w["H"], w["mid"]
    cid = await add_cand(client, w, "r3", "tk@x.com")
    mk = lambda who, **kw: client.post("/api/tasks", headers=H[who], json=kw)
    assert (await mk("r3", title="Chase docs", due_at=when(-1), candidate_id=cid)).status_code == 201
    assert (await mk("r3", title="Later", due_at=when(5), candidate_id=cid)).status_code == 201
    assert (await mk("r1", title="Nope", due_at=when(1), candidate_id=cid)).status_code == 404  # r1 can't see that candidate
    assert (await mk("r3", title="Bad", due_at="whenever")).status_code == 422
    assert (await mk("mgr", title="For r3", due_at=when(1), assignee_member_id=mid["r3"])).status_code == 404  # assignee outside mgr's scope
    tid = (await mk("mgr", title="Review pipeline", due_at=when(1), assignee_member_id=mid["r1"])).json()["id"]
    assert {t["title"] for t in (await client.get("/api/tasks", headers=H["r1"])).json()["items"]} == {"Review pipeline"}
    assert {t["title"] for t in (await client.get("/api/tasks", headers=H["r3"])).json()["items"]} == {"Chase docs", "Later"}
    assert {t["title"] for t in (await client.get("/api/tasks?overdue=true", headers=H["r3"])).json()["items"]} == {"Chase docs"}
    assert (await client.get("/api/tasks", headers=H["adm"])).json()["total"] == 3
    r3rows = (await client.get("/api/tasks", headers=H["r3"])).json()["items"]
    assert r3rows[0]["assignee_name"] == "r3" and r3rows[0]["candidate_name"] == "tk"
    assert (await client.patch(f"/api/tasks/{r3rows[0]['id']}", headers=H["r1"], json={"status": "done"})).status_code == 404
    assert (await client.patch(f"/api/tasks/{r3rows[0]['id']}", headers=H["r3"], json={"status": "done"})).status_code == 200
    assert (await client.get("/api/tasks", headers=H["r3"])).json()["total"] == 1 and (await client.get("/api/tasks?status=done", headers=H["r3"])).json()["total"] == 1
    assert (await client.patch(f"/api/tasks/{tid}", headers=H["r1"], json={"status": "done"})).status_code == 200  # the assignee may close it
    texts = [a["text"] for a in (await client.get(f"/api/candidates/{cid}", headers=H["r3"])).json()["activities"] if a["type"] == "task"]
    assert any("Completed task: Chase docs" in t for t in texts) and any("Follow-up task: Later" in t for t in texts)


# ---------- views ----------

async def test_dashboard_and_pipeline_show_what_each_role_may_see(client, w):
    H, mid = w["H"], w["mid"]
    a = await add_cand(client, w, "r3", "a@x.com")
    await add_cand(client, w, "r1", "b@x.com")
    await client.patch(f"/api/candidates/{a}/status", headers=H["r3"], json={"status": "interview"})
    with repo.tenant_context(w["t"]):  # an unassigned candidate, in the pool
        from app.db import new_id, now
        await repo.insert("candidates", {"_id": await new_id("c"), "name": "pool", "email": "p@x.com", "role": "R", "status": "applied", "owner_member_id": None, "created_at": now()})
    await client.post("/api/tasks", headers=H["r3"], json={"title": "overdue", "due_at": when(-2), "candidate_id": a})
    await client.post("/api/tasks", headers=H["r3"], json={"title": "soon", "due_at": when(1), "candidate_id": a})
    iid = (await client.post(f"/api/candidates/{a}/interviews", headers=H["r3"], json={"starts_at": when(-1)})).json()["id"]

    d = {k: (await client.get("/api/dashboard", headers=H[k])).json() for k in WHO}
    assert d["r3"]["candidates"] == {"total": 1, "by_stage": {"interview": 1}}  # only their own
    assert d["r1"]["candidates"]["total"] == 1 and d["r2"]["candidates"]["total"] == 0
    assert d["mgr"]["candidates"]["total"] == 3  # r1's, r3's (on the manager's job) and the pool
    assert d["adm"]["candidates"]["total"] == 3 and d["adm"]["candidates"]["by_stage"] == {"interview": 1, "applied": 2}
    job = next(j for j in d["r3"]["jobs"] if j["id"] == w["job"])
    assert (job["title"], job["client_name"], job["total"], job["by_stage"]) == ("Backend Engineer", "Acme Corp", 1, {"interview": 1})
    assert d["mgr"]["jobs"][0]["total"] == 2 and d["r2"]["jobs"] == []
    assert d["r3"]["pending"] == {"overdue_tasks": 1, "tasks_due_soon": 1, "interviews_awaiting_feedback": 1, "unassigned_candidates": 0}
    assert d["mgr"]["pending"]["unassigned_candidates"] == 1 and d["r1"]["pending"]["overdue_tasks"] == 0
    await client.patch(f"/api/interviews/{iid}", headers=H["r3"], json={"status": "completed", "result": "pass"})
    assert (await client.get("/api/dashboard", headers=H["r3"])).json()["pending"]["interviews_awaiting_feedback"] == 0

    board = (await client.get(f"/api/pipeline?job_id={w['job']}", headers=H["mgr"])).json()
    cols = {s["key"]: s for s in board["stages"]}
    assert board["total"] == 2 and cols["interview"]["count"] == 1 and cols["applied"]["count"] == 1 and cols["interview"]["candidates"][0]["name"] == "a"
    assert (await client.get("/api/pipeline", headers=H["r2"])).json()["total"] == 0

    wl = (await client.get("/api/org/workload", headers=H["adm"])).json()
    by = {m["member_id"]: m for m in wl["members"]}
    assert (by[mid["r3"]]["open_tasks"], by[mid["r3"]]["overdue_tasks"]) == (2, 1)


# ---------- tenant isolation of every new record ----------

async def test_other_tenants_records_and_files_are_unreachable(client, w):
    from app.db import new_id, now
    b = await make_tenant("B", scoped=True)
    ub = await add_user(b, "bm@b.com", "manager")
    hb = await login(client, "bm@b.com")
    bc = (await client.post("/api/clients", headers=hb, json={"name": "B Client"})).json()["id"]
    bj = (await client.post("/api/jobs", headers=hb, json={"title": "B Job", "client_id": bc})).json()["id"]
    await client.put(f"/api/jobs/{bj}/jd-file?filename=jd.pdf", headers=hb, content=b"%PDF B-SECRET")
    bcand = (await client.post("/api/candidates", headers=hb, json={"name": "Bob", "email": "bob@b.com", "job_id": bj})).json()["id"]
    await client.put(f"/api/candidates/{bcand}/resume?filename=cv.pdf", headers=hb, content=b"%PDF B-CV")
    btask = (await client.post("/api/tasks", headers=hb, json={"title": "B task", "due_at": when(1), "candidate_id": bcand})).json()["id"]
    biv = (await client.post(f"/api/candidates/{bcand}/interviews", headers=hb, json={"starts_at": when(1)})).json()["id"]
    with repo.tenant_context(b):
        bfile = (await repo.get("jobs", bj))["jd_file_id"]
        before = {c: await repo.count(c) for c in ("clients", "jobs", "candidates", "tasks", "interviews", "activities", "hiring_managers")}

    a = w["H"]["adm"]
    calls = [
        ("patch", f"/api/clients/{bc}", {"json": {"name": "hacked"}}), ("post", f"/api/clients/{bc}/contacts", {"json": {"name": "x", "email": "x@x.com"}}),
        ("get", f"/api/jobs/{bj}", {}), ("patch", f"/api/jobs/{bj}", {"json": {"status": "closed"}}), ("get", f"/api/jobs/{bj}/jd-file", {}),
        ("put", f"/api/jobs/{bj}/jd-file?filename=x.pdf", {"content": PDF}), ("post", f"/api/jobs/{bj}/updates", {"json": {"text": "x"}}),
        ("get", f"/api/candidates/{bcand}", {}), ("get", f"/api/candidates/{bcand}/resume", {}), ("put", f"/api/candidates/{bcand}/resume?filename=x.pdf", {"content": PDF}),
        ("patch", f"/api/candidates/{bcand}/status", {"json": {"status": "offer"}}), ("post", f"/api/candidates/{bcand}/feedback", {"json": {"text": "x"}}),
        ("post", f"/api/candidates/{bcand}/interviews", {"json": {"starts_at": when(1)}}), ("patch", f"/api/interviews/{biv}", {"json": {"status": "cancelled"}}),
        ("patch", f"/api/tasks/{btask}", {"json": {"status": "done"}}), ("post", "/api/tasks", {"json": {"title": "x", "due_at": when(1), "candidate_id": bcand}}),
    ]
    for method, path, kw in calls:
        assert (await getattr(client, method)(path, headers=a, **kw)).status_code == 404, (method, path)
    assert (await client.post("/api/jobs", headers=a, json={"title": "x", "client_id": bc})).status_code == 422
    assert (await client.post("/api/candidates", headers=a, json={"name": "x", "email": "x@x.com", "job_id": bj})).status_code == 422
    assert "B Client" not in str((await client.get("/api/clients", headers=a)).json()) and "B Job" not in str((await client.get("/api/jobs", headers=a)).json())
    assert "Bob" not in str((await client.get("/api/dashboard", headers=a)).json()) and "Bob" not in str((await client.get("/api/pipeline", headers=a)).json())
    assert (await client.get("/api/tasks?status=all", headers=a)).json()["total"] == 0
    with repo.tenant_context(w["t"]):  # the file seam itself: B's file id means nothing here, and a delete from here can't remove it
        assert await repo.read_file(bfile) is None
        await repo.delete_file(bfile)
    with repo.tenant_context(b):
        assert (await repo.read_file(bfile))[0] == b"%PDF B-SECRET"
        assert {c: await repo.count(c) for c in before} == before
    with pytest.raises(tenancy.NoTenantContext):
        await repo.read_file(bfile)
    with pytest.raises(tenancy.NoTenantContext):
        await repo.put_file("x.pdf", "application/pdf", PDF, "resume", "c1")
