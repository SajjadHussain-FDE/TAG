import re

from fastapi import APIRouter, Depends, HTTPException, Query

from . import repo
from .activity import log_activity
from .agent.graph import AgentNotConfigured, run_agent
from .auth import get_principal
from .db import new_id, now, ser
from .models import DEFAULT_DOCS, CandidateIn, CandidateReplyIn, ChatIn, DoneIn, ReceivedIn, Status, StatusIn
from .paging import PageParams, envelope

# Every route here needs a logged-in member; get_principal also puts the request inside that member's tenant.
router = APIRouter(prefix="/api", dependencies=[Depends(get_principal)])

ACTIVE_INTERVIEW = {"$in": ["scheduled", "rescheduled"]}


async def _all(coll: str, query: dict | None = None, sort=("_id", 1), limit: int | None = None, skip: int = 0) -> list[dict]:
    return [ser(r) for r in await repo.find(coll, query, sort, limit, skip)]


async def _names(rows: list[dict]) -> dict[str, str]:
    """candidate id -> name, only for the candidates these rows refer to."""
    cands = await _all("candidates", {"_id": {"$in": list({r["candidate_id"] for r in rows})}})
    return {c["id"]: c["name"] for c in cands}


@router.get("/hiring-managers")
async def hiring_managers():
    return await _all("hiring_managers")


@router.get("/candidates/roles")
async def candidate_roles():
    return await repo.distinct("candidates", "role")  # filter options for the whole tenant, not just one page


@router.get("/candidates")
async def candidates(p: PageParams = Depends(), status: Status | None = None, role: str | None = None, q: str | None = None):
    f: dict = {k: v for k, v in (("status", status), ("role", role)) if v}
    if q:
        f["name"] = {"$regex": re.escape(q), "$options": "i"}
    page = await _all("candidates", f, ("created_at", 1), p.limit, p.skip)
    ids = [c["id"] for c in page]  # enrich only this page
    hm_ids = [c["hiring_manager_id"] for c in page if c.get("hiring_manager_id")]
    hms = {h["id"]: h["name"] for h in await _all("hiring_managers", {"_id": {"$in": hm_ids}})}
    docs: dict[str, list] = {}
    for d in await _all("documents", {"candidate_id": {"$in": ids}}):
        docs.setdefault(d["candidate_id"], []).append(d)
    nxt: dict[str, str] = {}
    for i in await _all("interviews", {"candidate_id": {"$in": ids}, "status": ACTIVE_INTERVIEW}, ("starts_at", 1)):
        nxt.setdefault(i["candidate_id"], i["starts_at"])  # sorted, so first = soonest
    items = [
        {
            **c,
            "hiring_manager": hms.get(c.get("hiring_manager_id")),
            "docs_received": sum(d["received"] for d in docs.get(c["id"], [])),
            "docs_total": len(docs.get(c["id"], [])),
            "next_interview": nxt.get(c["id"]),
        }
        for c in page
    ]
    return envelope(items, await repo.count("candidates", f), p)


@router.post("/candidates", status_code=201)
async def create_candidate(body: CandidateIn):
    if body.hiring_manager_id and not await repo.get("hiring_managers", body.hiring_manager_id):
        raise HTTPException(422, "Unknown hiring manager")  # scoped lookup: another tenant's manager doesn't exist here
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
    old = await repo.find_one_and_update("candidates", {"_id": cid}, {"status": body.status})  # returns the pre-update doc
    if not old:
        raise HTTPException(404, "Candidate not found")
    await log_activity(cid, f"Status {old['status']} -> {body.status}")
    return {"ok": True}


@router.patch("/documents/{did}")
async def set_document(did: str, body: ReceivedIn):
    d = await repo.find_one_and_update("documents", {"_id": did}, {"received": body.received})
    if not d:
        raise HTTPException(404, "Document not found")
    await log_activity(d["candidate_id"], f"{'Marked' if body.received else 'Unmarked'} '{d['name']}' received")
    return {"ok": True}


@router.patch("/onboarding/{oid}")
async def set_onboarding(oid: str, body: DoneIn):
    o = await repo.find_one_and_update("onboarding", {"_id": oid}, {"done": body.done})
    if not o:
        raise HTTPException(404, "Item not found")
    await log_activity(o["candidate_id"], f"{'Completed' if body.done else 'Reopened'} onboarding item '{o['title']}'")
    return {"ok": True}


@router.get("/messages")
async def messages(p: PageParams = Depends()):
    rows = await _all("messages", sort=("created_at", -1), limit=p.limit, skip=p.skip)  # newest first
    names = await _names(rows)
    return envelope([{**m, "candidate_name": names.get(m["candidate_id"])} for m in rows], await repo.count("messages"), p)


@router.get("/interviews")
async def interviews(p: PageParams = Depends(), from_: str | None = Query(None, alias="from"), to: str | None = None):
    """`from`/`to` are wall-clock bounds like 2026-12-01 / 2027-01-01 (from inclusive, to exclusive); e.g. one calendar month."""
    f = {"starts_at": {k: v for k, v in (("$gte", from_), ("$lt", to)) if v}} if (from_ or to) else {}
    rows = await _all("interviews", f, ("starts_at", 1), p.limit, p.skip)
    names = await _names(rows)
    return envelope([{**i, "candidate_name": names.get(i["candidate_id"])} for i in rows], await repo.count("interviews", f), p)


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
    return await _run(f"[Candidate reply from {c['name']} ({c['ref']})]: {body.message}")
