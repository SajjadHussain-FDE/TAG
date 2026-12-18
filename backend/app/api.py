from fastapi import APIRouter, HTTPException

from . import repo
from .agent.graph import AgentNotConfigured, run_agent
from .db import new_id, now, ser
from .models import DEFAULT_DOCS, CandidateIn, CandidateReplyIn, ChatIn, DoneIn, ReceivedIn, StatusIn

router = APIRouter(prefix="/api")

ACTIVE_INTERVIEW = {"$in": ["scheduled", "rescheduled"]}


async def _all(coll: str, query: dict | None = None, sort=("_id", 1), limit: int | None = None) -> list[dict]:
    return [ser(r) for r in await repo.find(coll, query, sort, limit)]


@router.get("/hiring-managers")
async def hiring_managers():
    return await _all("hiring_managers")


@router.get("/candidates")
async def candidates():
    hms = {h["id"]: h["name"] for h in await _all("hiring_managers")}
    docs: dict[str, list] = {}
    for d in await _all("documents"):
        docs.setdefault(d["candidate_id"], []).append(d)
    nxt: dict[str, str] = {}
    for i in await _all("interviews", {"status": ACTIVE_INTERVIEW}, ("starts_at", 1)):
        nxt.setdefault(i["candidate_id"], i["starts_at"])  # sorted, so first = soonest
    return [
        {
            **c,
            "hiring_manager": hms.get(c.get("hiring_manager_id")),
            "docs_received": sum(d["received"] for d in docs.get(c["id"], [])),
            "docs_total": len(docs.get(c["id"], [])),
            "next_interview": nxt.get(c["id"]),
        }
        for c in await _all("candidates")
    ]


@router.post("/candidates", status_code=201)
async def create_candidate(body: CandidateIn):
    cid = await new_id("c")
    await repo.insert("candidates", {"_id": cid, **body.model_dump(), "status": "applied", "notes": "", "created_at": now()})
    for name in DEFAULT_DOCS:
        await repo.insert(
            "documents", {"_id": await new_id("d"), "candidate_id": cid, "name": name, "received": False, "last_requested_at": None}
        )
    return ser(await repo.get("candidates", cid))


@router.get("/candidates/{cid}")
async def candidate_detail(cid: str):
    c = await repo.get("candidates", cid)
    if not c:
        raise HTTPException(404, "Candidate not found")
    q = {"candidate_id": cid}
    return {
        **ser(c),
        "hiring_manager": ser(await repo.get("hiring_managers", c.get("hiring_manager_id"))),
        "documents": await _all("documents", q),
        "interviews": await _all("interviews", q, ("starts_at", 1)),
        "onboarding": await _all("onboarding", q),
        "messages": await _all("messages", q, ("created_at", 1)),
        "activities": await _all("activities", q, ("created_at", -1), 100),
    }


@router.patch("/candidates/{cid}/status")
async def set_status(cid: str, body: StatusIn):
    if not await repo.update("candidates", {"_id": cid}, {"status": body.status}):
        raise HTTPException(404, "Candidate not found")
    return {"ok": True}


@router.patch("/documents/{did}")
async def set_document(did: str, body: ReceivedIn):
    if not await repo.update("documents", {"_id": did}, {"received": body.received}):
        raise HTTPException(404, "Document not found")
    return {"ok": True}


@router.patch("/onboarding/{oid}")
async def set_onboarding(oid: str, body: DoneIn):
    if not await repo.update("onboarding", {"_id": oid}, {"done": body.done}):
        raise HTTPException(404, "Item not found")
    return {"ok": True}


@router.get("/messages")
async def messages():
    names = {c["id"]: c["name"] for c in await _all("candidates")}
    rows = await _all("messages", sort=("created_at", -1), limit=200)  # deliberate cap: newest 200
    return [{**m, "candidate_name": names.get(m["candidate_id"])} for m in rows]


@router.get("/interviews")
async def interviews():
    names = {c["id"]: c["name"] for c in await _all("candidates")}
    rows = await _all("interviews", sort=("starts_at", 1))
    return [{**i, "candidate_name": names.get(i["candidate_id"])} for i in rows]


async def _run(text: str):
    try:
        return await run_agent(text)
    except AgentNotConfigured as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        raise HTTPException(502, f"Agent error: {e}")


@router.post("/agent/chat")
async def agent_chat(body: ChatIn):
    return await _run(body.message)


@router.post("/agent/candidate-reply")
async def candidate_reply(body: CandidateReplyIn):
    c = await repo.get("candidates", body.candidate_id)
    if not c:
        raise HTTPException(404, "Candidate not found")
    await repo.insert(
        "messages",
        {
            "_id": await new_id("m"),
            "candidate_id": c["_id"],
            "direction": "in",
            "to_addr": "tag@recruiting",
            "subject": "Re: (candidate reply)",
            "body": body.message,
            "created_at": now(),
        },
    )
    return await _run(f"[Candidate reply from {c['name']} ({c['_id']})]: {body.message}")
