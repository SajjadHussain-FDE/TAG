import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from . import access, ai, files, repo, tenancy, workflow
from .activity import log_activity
from .agent.graph import AgentNotConfigured, run_agent
from .agent.tools import _valid_iso
from .auth import Principal, get_principal, require_cap
from .db import new_id, now, ser
from .models import (DEFAULT_DOCS, AssignIn, BulkAssignIn, CandidateIn, CandidateReplyIn, ChatIn, DoneIn, FeedbackIn, InterviewIn,
                     InterviewPatch, ReceivedIn, StatusIn)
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


async def _by_visible_candidate() -> dict:
    """Restrict a candidate-child collection (messages, interviews) to candidates the caller may see."""
    ids = await access.visible_candidate_ids()
    return {} if ids is None else {"candidate_id": {"$in": ids}}


@router.get("/hiring-managers")
async def hiring_managers():
    return await _all("hiring_managers")


@router.get("/candidates/roles")
async def candidate_roles():
    return await repo.distinct("candidates", "role", await access.candidate_filter())  # filter options for what the caller can see


@router.get("/candidates")
async def candidates(p: PageParams = Depends(), status: str | None = None, role: str | None = None, q: str | None = None, job_id: str | None = None):
    if status:  # inside one job the key must belong to that job's flow; across jobs, to any flow
        job = await repo.get("jobs", job_id) if job_id else None
        if job_id and job:
            await workflow.require_stage(status, job.get("flow_id"))
        elif status not in [s["key"] for s in await workflow.all_stages()]:
            raise HTTPException(422, "Unknown stage")
    f: dict = {k: v for k, v in (("status", status), ("role", role), ("job_id", job_id)) if v} | await access.candidate_filter()
    if q:
        f["name"] = {"$regex": re.escape(q), "$options": "i"}
    page = await _all("candidates", f, ("created_at", 1), p.limit, p.skip)
    ids = [c["id"] for c in page]  # enrich only this page
    hm_ids = [c["hiring_manager_id"] for c in page if c.get("hiring_manager_id")]
    hms = {h["id"]: h["name"] for h in await _all("hiring_managers", {"_id": {"$in": hm_ids}})}
    jobs = {j["id"]: j for j in await _all("jobs", {"_id": {"$in": [c["job_id"] for c in page if c.get("job_id")]}})}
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
            "job_title": jobs.get(c.get("job_id"), {}).get("title"),
            "client_name": jobs.get(c.get("job_id"), {}).get("client_name"),
            "docs_received": sum(d["received"] for d in docs.get(c["id"], [])),
            "docs_total": len(docs.get(c["id"], [])),
            "next_interview": nxt.get(c["id"]),
        }
        for c in page
    ]
    return envelope(items, await repo.count("candidates", f), p)


@router.post("/candidates", status_code=201)
async def create_candidate(body: CandidateIn):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(422, "A valid email is required")
    if body.hiring_manager_id and not await repo.get("hiring_managers", body.hiring_manager_id):
        raise HTTPException(422, "Unknown hiring manager")  # scoped lookup: another tenant's manager doesn't exist here
    job = await repo.find_one("jobs", {"_id": body.job_id, **await access.job_filter()}) if body.job_id else None
    if body.job_id and not job:
        raise HTTPException(422, "Unknown job")  # not shared with the caller counts as unknown
    role = job["title"] if job else body.role.strip()
    if not role:
        raise HTTPException(422, "Pick a job (or give a role)")
    dup = await repo.find_one("candidates", {"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}})
    if dup:  # one candidate = one role for now, so a second record for the same person is refused
        raise HTTPException(409, "That candidate already exists" if await access.candidate(dup["_id"]) else "That email is already in the system: ask your manager")
    cid = await new_id("c")
    owner = tenancy.current_member.get()[0]  # whoever adds a candidate owns it until someone reassigns
    await repo.insert("candidates", {
        "_id": cid, "name": body.name.strip(), "email": email, "role": role, "job_id": job["_id"] if job else None,
        "hiring_manager_id": job["client_contact_id"] if job else body.hiring_manager_id,  # the job's client contact is who we notify
        "phone": body.phone.strip(), "current_company": body.current_company.strip(), "experience_years": body.experience_years,
        "source": body.source.strip(), "resume_file_id": None, "owner_member_id": owner, "status": (await workflow.keys(job.get("flow_id") if job else None))[0],
        "notes": "", "created_at": now(), "stage_changed_at": now(),
    })
    await access.record_assignment("candidate", cid, owner)
    for name in DEFAULT_DOCS:
        await repo.insert(
            "documents", {"_id": await new_id("d"), "candidate_id": cid, "name": name, "received": False, "last_requested_at": None}
        )
    return ser(await repo.get("candidates", cid))


@router.get("/candidates/{cid}")
async def candidate_detail(cid: str):
    c = await access.candidate(cid)
    if not c:
        raise HTTPException(404, "Candidate not found")
    q = {"candidate_id": cid}
    return {
        **ser(c),
        "hiring_manager": ser(await repo.get("hiring_managers", c.get("hiring_manager_id"))),
        "job": ser(await repo.get("jobs", c.get("job_id"))),
        "documents": await _all("documents", q),
        "interviews": await _all("interviews", q, ("starts_at", 1)),
        "onboarding": await _all("onboarding", q),
        "messages": await _all("messages", q, ("created_at", 1)),
        "activities": await _all("activities", q, ("created_at", -1), 100),
    }


@router.patch("/candidates/{cid}/status")
async def set_status(cid: str, body: StatusIn):
    c = await access.candidate(cid)
    if not c:
        raise HTTPException(404, "Candidate not found")
    await workflow.require_stage(body.status, await workflow.flow_of(c))
    if c["status"] != body.status:
        await workflow.move_stage(c, body.status)
    return {"ok": True}


@router.put("/candidates/{cid}/resume")
async def upload_resume(cid: str, request: Request, filename: str):
    c = await access.candidate(cid)
    if not c:
        raise HTTPException(404, "Candidate not found")
    fid = await files.store(request, filename, "resume", cid)
    await repo.delete_file(c.get("resume_file_id"))
    await repo.update("candidates", {"_id": cid}, {"resume_file_id": fid})
    await log_activity(cid, f"Uploaded resume {filename}", "note")
    await ai.try_parse("resume", {**c, "resume_file_id": fid})
    return {"ok": True}


@router.get("/candidates/{cid}/resume")
async def download_resume(cid: str):
    c = await access.candidate(cid)
    if not c:
        raise HTTPException(404, "Candidate not found")
    return await files.download(c.get("resume_file_id"))


@router.post("/candidates/{cid}/feedback", status_code=201)
async def client_feedback(cid: str, body: FeedbackIn):
    """What the client said about this candidate (kept in the history; it does not move the stage by itself)."""
    if not await access.candidate(cid):
        raise HTTPException(404, "Candidate not found")
    if not body.text.strip():
        raise HTTPException(422, "Feedback needs text")
    await log_activity(cid, body.text.strip(), "feedback", {"decision": body.decision})
    return {"ok": True}


@router.post("/candidates/{cid}/interviews", status_code=201)
async def create_interview(cid: str, body: InterviewIn):
    c = await access.candidate(cid)
    when = _valid_iso(body.starts_at)
    if not c:
        raise HTTPException(404, "Candidate not found")
    if not when:
        raise HTTPException(422, "starts_at must be like 2026-12-22T14:00")
    hm = await repo.get("hiring_managers", body.interviewer_id) if body.interviewer_id else None
    if body.interviewer_id and not hm:
        raise HTTPException(422, "Unknown interviewer")
    if not hm and not body.interviewer:  # nobody named: default to the job's client contact
        hm = await repo.get("hiring_managers", c.get("hiring_manager_id"))
    iid = await new_id("i")
    await repo.insert("interviews", {
        "_id": iid, "candidate_id": cid, "starts_at": when, "duration_min": body.duration_min, "status": "scheduled", "round": body.round,
        "mode": body.mode, "interviewer_id": hm["_id"] if hm else None, "interviewer": hm["name"] if hm else body.interviewer,
        "note": body.note, "result": None, "feedback": "",
    })
    await log_activity(cid, f"Interview {body.round or ''} scheduled for {when.replace('T', ' ')}".replace("  ", " "), "interview", {"interview_id": iid})
    return {"id": iid}


@router.patch("/interviews/{iid}")
async def update_interview(iid: str, body: InterviewPatch):
    iv = await repo.get("interviews", iid)
    if not iv or not await access.candidate(iv["candidate_id"]):
        raise HTTPException(404, "Interview not found")
    fields = body.model_dump(exclude_none=True)
    if "starts_at" in fields:
        fields["starts_at"] = _valid_iso(fields["starts_at"])
        if not fields["starts_at"]:
            raise HTTPException(422, "starts_at must be like 2026-12-22T14:00")
    if fields:
        await repo.update("interviews", {"_id": iid}, fields)
        await log_activity(iv["candidate_id"], "Interview updated: " + ", ".join(f"{k}={v}" for k, v in fields.items() if k != "feedback") +
                           (" (feedback added)" if "feedback" in fields else ""), "interview", {"interview_id": iid})
    return {"ok": True}


@router.patch("/documents/{did}")
async def set_document(did: str, body: ReceivedIn):
    d = await repo.get("documents", did)
    if not d or not await access.candidate(d["candidate_id"]):
        raise HTTPException(404, "Document not found")
    await repo.update("documents", {"_id": did}, {"received": body.received})
    await log_activity(d["candidate_id"], f"{'Marked' if body.received else 'Unmarked'} '{d['name']}' received")
    return {"ok": True}


@router.patch("/onboarding/{oid}")
async def set_onboarding(oid: str, body: DoneIn):
    o = await repo.get("onboarding", oid)
    if not o or not await access.candidate(o["candidate_id"]):
        raise HTTPException(404, "Item not found")
    await repo.update("onboarding", {"_id": oid}, {"done": body.done})
    await log_activity(o["candidate_id"], f"{'Completed' if body.done else 'Reopened'} onboarding item '{o['title']}'")
    return {"ok": True}


@router.get("/messages")
async def messages(p: PageParams = Depends()):
    f = await _by_visible_candidate()
    rows = await _all("messages", f, ("created_at", -1), p.limit, p.skip)  # newest first
    names = await _names(rows)
    return envelope([{**m, "candidate_name": names.get(m["candidate_id"])} for m in rows], await repo.count("messages", f), p)


@router.get("/interviews")
async def interviews(p: PageParams = Depends(), from_: str | None = Query(None, alias="from"), to: str | None = None):
    """`from`/`to` are wall-clock bounds like 2026-12-01 / 2027-01-01 (from inclusive, to exclusive); e.g. one calendar month."""
    f = {"starts_at": {k: v for k, v in (("$gte", from_), ("$lt", to)) if v}} if (from_ or to) else {}
    f |= await _by_visible_candidate()
    rows = await _all("interviews", f, ("starts_at", 1), p.limit, p.skip)
    names = await _names(rows)
    return envelope([{**i, "candidate_name": names.get(i["candidate_id"])} for i in rows], await repo.count("interviews", f), p)


async def _run(text: str, candidate_id: str | None = None):
    try:
        return await run_agent(text, candidate_id)
    except AgentNotConfigured as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        raise HTTPException(502, f"Agent error: {e}")


@router.post("/agent/chat")
async def agent_chat(body: ChatIn):
    if body.candidate_id and not await access.candidate(body.candidate_id):
        raise HTTPException(404, "Candidate not found")
    return await _run(body.message, body.candidate_id)


@router.post("/agent/candidate-reply")
async def candidate_reply(body: CandidateReplyIn):
    c = await access.candidate(body.candidate_id)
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
    return await _run(f"[Candidate reply from {c['name']} ({c['ref']})]: {body.message}", c["_id"])


@router.post("/candidates/{cid}/assign")
async def assign_candidate(cid: str, body: AssignIn, p: Principal = Depends(require_cap("candidates.assign"))):
    """Both must be in the caller's scope: the candidate AND the new owner (null = back to the unassigned pool)."""
    if not await access.candidate(cid):
        raise HTTPException(404, "Candidate not found")
    if body.member_id and not await access.assignee(body.member_id):
        raise HTTPException(404, "Member not found")
    await repo.update("candidates", {"_id": cid}, {"owner_member_id": body.member_id})
    await access.record_assignment("candidate", cid, body.member_id)
    return {"ok": True}


@router.post("/candidates/bulk-assign")
async def bulk_assign(body: BulkAssignIn, p: Principal = Depends(require_cap("candidates.assign"))):
    """Silently skips ids the caller can't see (they count as not found), so it can never touch out-of-scope rows."""
    if body.member_id and not await access.assignee(body.member_id):
        raise HTTPException(404, "Member not found")
    ids = [c["_id"] for c in await repo.find("candidates", {"_id": {"$in": body.candidate_ids}, **await access.candidate_filter()})]
    await repo.update_many("candidates", {"_id": {"$in": ids}}, {"owner_member_id": body.member_id})
    for i in ids:
        await access.record_assignment("candidate", i, body.member_id)
    return {"assigned": len(ids)}
