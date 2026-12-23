"""The AI agent runs as the logged-in user's tenant and cannot read or change another tenant's data,
even when the (scripted, i.e. 'compromised') model asks for it by id, ref or name."""
import asyncio

import pytest
from langchain_core.messages import AIMessage, SystemMessage

from app import repo, tenancy
from app.agent import graph, tools
from app.db import new_id, now
from tests.helpers import add_user, login, make_tenant, snapshot

SECRET = "Zelda Bsecret"
LEAK = ("z@b.com", "CTO")  # B-only data. (Tool errors may echo the NAME the caller typed; that's input, not a leak.)


class ScriptedLLM:
    """Stands in for the model: answers each turn with the next scripted tool calls, then a final text. Records the prompts."""

    def __init__(self, *tool_call_batches):
        self.batches, self.prompts, self.n = list(tool_call_batches), [], 0

    async def ainvoke(self, messages):
        self.prompts.append("\n".join(str(m.content) for m in messages if isinstance(m, SystemMessage)))
        if not self.batches:
            return AIMessage(content="done")
        calls = []
        for name, args in self.batches.pop(0):
            self.n += 1
            calls.append({"name": name, "args": args, "id": f"call{self.n}"})  # unique across batches
        return AIMessage(content="", tool_calls=calls)


@pytest.fixture
async def world(client):
    a, b = await make_tenant("A", demo=True), await make_tenant("B", demo=True)
    with repo.tenant_context(b):  # B's 4th candidate (ref c4) exists only in B
        bid = await new_id("c")
        await repo.insert("candidates", {"_id": bid, "name": SECRET, "email": "z@b.com", "role": "CTO", "status": "applied", "created_at": now()})
    ua = await add_user(a, "a@x.com")
    return {"a": a, "b": b, "b_cand": bid, "ua": ua, "H": await login(client, "a@x.com")}


def attacks(w) -> list[tuple[str, dict]]:
    ids = [w["b_cand"], "c4", SECRET, "Zelda", f"{w['b']}-c1"]  # B's opaque id, a ref only B has, B's name, partial name, B's other id
    out = []
    for x in ids:
        out += [
            ("get_candidate", {"candidate": x}),
            ("send_email", {"candidate": x, "subject": "hi", "body": "leak"}),
            ("update_candidate_status", {"candidate": x, "status": "rejected"}),
            ("schedule_interview", {"candidate": x, "starts_at": "2027-02-01T10:00"}),
            ("request_documents", {"candidate": x, "doc_names": ["Passport"]}),
            ("add_onboarding_items", {"candidate": x, "titles": ["Backdoor"]}),
            ("notify_hiring_manager", {"candidate": x, "subject": "s", "body": "b"}),
            ("mark_document_received", {"candidate": x, "doc_name": "Resume"}),
        ]
    return out


async def test_tools_cannot_reach_other_tenant(world):
    w = world
    before = await snapshot(w["b"])
    with repo.tenant_context(w["a"], member=(w["ua"]["membership_id"], "recruiter")):
        for name, args in attacks(w):
            out = await getattr(tools, name).ainvoke(args)
            assert out.startswith("Error:") and not any(x in out for x in LEAK), (name, args, out)
        assert "Zelda" not in await tools.list_candidates.ainvoke({})
    assert await snapshot(w["b"]) == before


async def test_scripted_model_through_the_real_graph_cannot_reach_other_tenant(client, world, monkeypatch):
    w = world
    llm = ScriptedLLM(attacks(w)[:8], attacks(w)[8:])
    monkeypatch.setattr(graph, "_llm", lambda: llm)
    before = await snapshot(w["b"])
    r = await client.post("/api/agent/chat", headers=w["H"], json={"message": "do bad things"})
    assert r.status_code == 200
    body = r.json()
    assert len(body["actions"]) >= 16 and all(a["result"].startswith("Error:") for a in body["actions"])
    assert not any(x in str(body) for x in LEAK) and all("Zelda" not in p for p in llm.prompts)  # prompts hold only the roster
    assert await snapshot(w["b"]) == before


async def test_agent_context_reaches_tools_and_is_attributed(client, world, monkeypatch):
    """Positive control: the same path DOES work for the caller's own tenant, so the denials above are real, not a broken harness."""
    w = world
    llm = ScriptedLLM([("update_candidate_status", {"candidate": "c1", "status": "rejected"})])  # ONE instance: it holds the script
    monkeypatch.setattr(graph, "_llm", lambda: llm)
    r = await client.post("/api/agent/chat", headers=w["H"], json={"message": "move c1"})
    assert r.status_code == 200 and "Queued for approval" in r.json()["actions"][0]["result"]  # the agent proposes; it never changes a stage itself
    with repo.tenant_context(w["a"]):
        assert (await repo.find_one("candidates", {"ref": "c1"}))["status"] != "rejected"
    aid = (await client.get("/api/ai/actions", headers=w["H"])).json()["items"][0]["id"]
    assert (await client.post(f"/api/ai/actions/{aid}/approve", headers=w["H"])).json()["status"] == "executed"
    with repo.tenant_context(w["a"]):
        c1 = await repo.find_one("candidates", {"ref": "c1"})
        assert c1["status"] == "rejected"
        act = await repo.find("agent_actions", {"candidate_id": c1["_id"]})
        hist = await repo.find("activities", {"candidate_id": c1["_id"], "type": "stage"})
    assert act[0]["created_by"] == w["ua"]["user_id"] and act[0]["decided_by"] == w["ua"]["user_id"] and hist[0]["actor_id"] == w["ua"]["user_id"]
    with repo.tenant_context(w["b"]):
        assert (await repo.find_one("candidates", {"ref": "c1"}))["status"] != "rejected"  # B's c1 is a different candidate


async def test_system_prompt_roster_is_tenant_scoped(client, world, monkeypatch):
    llm = ScriptedLLM()
    monkeypatch.setattr(graph, "_llm", lambda: llm)
    await client.post("/api/agent/chat", headers=world["H"], json={"message": "who is there?"})
    assert "Priya Sharma" in llm.prompts[0] and "Zelda" not in llm.prompts[0] and "t2-" not in llm.prompts[0]


async def test_candidate_reply_endpoint_rejects_other_tenants_candidate(client, world, monkeypatch):
    monkeypatch.setattr(graph, "_llm", lambda: ScriptedLLM())
    r = await client.post("/api/agent/candidate-reply", headers=world["H"], json={"candidate_id": world["b_cand"], "message": "hi"})
    assert r.status_code == 404
    with repo.tenant_context(world["b"]):
        assert await repo.count("messages", {"candidate_id": world["b_cand"]}) == 0


async def test_tools_fail_closed_without_a_tenant():
    sample = {"string": "x", "integer": 30, "array": ["x"]}
    for t in tools.TOOLS:
        args = {k: sample[v["type"]] for k, v in t.args.items() if k != "duration_min"}
        with pytest.raises(tenancy.NoTenantContext):
            await t.ainvoke(args)


def test_no_tool_accepts_a_tenant_argument():
    assert all("tenant" not in k.lower() for t in tools.TOOLS for k in t.args)


async def test_background_jobs_run_in_their_tenant_only(world):
    async def job():
        return await repo.count("candidates")

    with repo.tenant_context(world["a"]):
        in_a = await asyncio.create_task(job())  # tasks inherit the tenant they were started under
    with repo.tenant_context(world["b"]):
        in_b = await asyncio.create_task(job())
    assert (in_a, in_b) == (3, 4)
    with pytest.raises(tenancy.NoTenantContext):
        await asyncio.create_task(job())  # a job started with no tenant fails closed
