"""The agent follows the candidate's own hiring flow: it is told that flow and the current stage's rules, and the tools enforce them."""
import pytest

from app import repo, tenancy, workflow
from app.agent import graph, tools
from tests.helpers import add_user, login, make_tenant
from tests.test_agent_isolation import ScriptedLLM

FLOW = [
    {"key": "intake", "label": "Intake", "kind": "active", "goal": "Collect the candidate's availability", "exit": "A start date is known",
     "actions": ["request_documents"]},
    {"key": "offer", "label": "Offer", "kind": "active", "next": ["joined"]},
    {"key": "joined", "label": "Joined", "kind": "won"},
    {"key": "out", "label": "Out", "kind": "lost"},
]


@pytest.fixture
async def w(client):
    t = await make_tenant("A", demo=True)
    u = await add_user(t, "mgr@a.com", "manager")
    H = await login(client, "mgr@a.com")
    fid = (await client.post("/api/workflow/flows", headers=H, json={"name": "Fast track", "stages": FLOW})).json()["id"]
    job = (await client.post("/api/jobs", headers=H, json={"title": "Fast job", "flow_id": fid})).json()
    cid = (await client.post("/api/candidates", headers=H, json={"name": "Fiona Fast", "email": "fiona@x.com", "job_id": job["id"]})).json()["id"]
    return {"t": t, "u": u, "H": H, "fid": fid, "cid": cid}


def ctx(w):
    return repo.tenant_context(w["t"], actor=w["u"]["user_id"], member=(w["u"]["membership_id"], "manager"))


async def test_flow_schema_validates_next_and_actions(client, w):
    put = lambda stages: client.put(f"/api/workflow/flows/{w['fid']}", headers=w["H"], json={"name": "Fast track", "stages": stages})
    assert (await put([{**FLOW[0], "next": ["nope"]}, *FLOW[1:]])).status_code == 422
    assert (await put([{**FLOW[0], "actions": ["delete_everything"]}, *FLOW[1:]])).status_code == 422
    assert (await put([{**FLOW[0], "goal": "x" * 301}, *FLOW[1:]])).status_code == 422
    assert (await put(FLOW)).status_code == 200


async def test_legacy_stages_without_playbook_fields_still_work(client, w):
    plain = [{"key": "a", "label": "A", "kind": "active"}, {"key": "b", "label": "B", "kind": "active"}, {"key": "w", "label": "W", "kind": "won"}, {"key": "l", "label": "L", "kind": "lost"}]
    assert workflow.allowed_next(plain, "a") == ["b", "l"] and workflow.allowed_next(plain, "b") == ["w", "l"] and workflow.allowed_next(plain, "w") == []


async def test_scoped_prompt_has_only_this_candidates_flow_and_stage_rules(client, w, monkeypatch):
    llm = ScriptedLLM()
    monkeypatch.setattr(graph, "_llm", lambda: llm)
    r = await client.post("/api/agent/candidate-reply", headers=w["H"], json={"candidate_id": w["cid"], "message": "I can start in March"})
    assert r.status_code == 200
    p = llm.prompts[0]
    assert "Fast track" in p and "Collect the candidate's availability" in p and "A start date is known" in p
    assert "Allowed next stages: offer, out" in p and "I can start in March" in p  # the reply is in the thread the agent sees
    assert "screening" not in p  # the company default's stages are not shown for a candidate on another flow


async def test_status_tool_only_moves_along_the_flow(client, w):
    with ctx(w):
        assert (await tools.update_candidate_status.ainvoke({"candidate": "Fiona", "status": "joined"})).startswith("Error:")  # skips 'offer'
        assert (await tools.update_candidate_status.ainvoke({"candidate": "Fiona", "status": "screening"})).startswith("Error:")  # not in this flow
        assert "Queued" in await tools.update_candidate_status.ainvoke({"candidate": "Fiona", "status": "offer"})
        assert "Queued" in await tools.update_candidate_status.ainvoke({"candidate": "Fiona", "status": "out"})  # a lost stage is always allowed
        assert await repo.count("agent_actions", {"kind": "stage.change"}) == 2


async def test_stage_can_restrict_the_tools(client, w):
    with ctx(w):
        out = await tools.send_email.ainvoke({"candidate": "Fiona", "subject": "hi", "body": "x"})
        assert out.startswith("Error:") and "not allowed" in out and await repo.count("agent_actions", {}) == 0
        assert "Queued" in await tools.request_documents.ainvoke({"candidate": "Fiona", "doc_names": ["Passport"]})  # the one allowed here
