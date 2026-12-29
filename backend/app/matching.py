"""Rank the resumes uploaded for a job. A resume belongs to one job, so its result lives on the resume record:
`matchStatus` (Queued / Scoring / Done / Failed), `matchError` and `match` (the last result, kept while re-scoring)."""
import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import access, jobs, llm, repo, resume_parse, scoring, tenancy
from .activity import audit, worked_on
from .auth import get_principal
from .db import now

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/matches", dependencies=[Depends(get_principal)])

AI_TIMEOUT = 90
GROUP = {"Pass": 0, "Partial": 1, "Fail": 2}  # candidates with every must-have are listed first
SHORTLIST_ABOVE = 85
_duties = asyncio.Lock()  # one reading of a JD's responsibilities, shared by every candidate


# ---------- background ----------

async def queue(rid: str) -> None:
    await repo.update("resumes", {"_id": rid}, {"matchStatus": "Queued", "matchError": ""})
    jobs.spawn(tenancy.require_tenant(), _score, rid)


async def run(jd: dict) -> int:
    """Queue every parsed resume of this job that has no current result. Returns how many."""
    key = scoring.fingerprint(jd)
    todo = [r for r in await repo.find("resumes", {"jd": jd["ref"], "status": "Parsed"})
            if r.get("matchStatus") not in ("Queued", "Scoring")
            and not (r.get("matchStatus") == "Done" and r["match"]["key"] == key)]
    for r in todo:
        await queue(r["_id"])
    return len(todo)


async def resume_pending() -> None:
    """At startup: whatever a restart interrupted goes back in the queue."""
    with repo.platform():
        pending = await repo.find("resumes", {"matchStatus": {"$in": ["Queued", "Scoring"]}})
        await repo.update_many("resumes", {"matchStatus": "Scoring"}, {"matchStatus": "Queued"})
    for r in pending:
        jobs.spawn(r["tenant_id"], _score, r["_id"])


async def _responsibilities(ref: str) -> list[str]:
    async with _duties:
        jd = await repo.find_one("jds", {"ref": ref})
        text = jd.get("jdText", "")
        if not text:
            return []
        saved = jd.get("responsibilities")
        if saved and saved["hash"] == scoring.digest(text):
            return saved["items"]
        x = await llm.ask(scoring.Duties, scoring.DUTIES_PROMPT, text, timeout=AI_TIMEOUT, busy_waits=(5, 20))
        items = scoring.duties_of(x, text)
        await repo.update("jds", {"_id": jd["_id"]}, {"responsibilities": {"hash": scoring.digest(text), "items": items}})
        return items


async def _text(r: dict) -> str:
    if r.get("text"):
        return r["text"]
    got = await repo.read_file(r["fileId"])  # parsed before the text was kept
    if not got:
        raise ValueError("The original file is missing. Upload it again.")
    ext = r["fileName"].rsplit(".", 1)[-1].lower()
    text, _ = resume_parse.mask(await asyncio.to_thread(resume_parse.extract_text, ext, got[0]))
    await repo.update("resumes", {"_id": r["_id"]}, {"text": text})
    return text


async def _score(rid: str) -> None:
    r = await repo.find_one_and_update("resumes", {"_id": rid, "status": "Parsed", "matchStatus": "Queued"}, {"matchStatus": "Scoring"})
    if not r:
        return
    try:
        jd = await repo.find_one("jds", {"ref": r["jd"]})
        if not jd:
            raise ValueError("The job description no longer exists.")
        text = await _text(r)
        criteria = scoring.criteria_of(jd, await _responsibilities(jd["ref"]))
        judged = scoring.Judged(judgments=[])
        if criteria:
            judged = await llm.ask(scoring.Judged, scoring.PROMPT, scoring.question(criteria, text), timeout=AI_TIMEOUT, busy_waits=(5, 20))
        result = scoring.score(jd, r, criteria, judged, text) | {"key": scoring.fingerprint(jd), "rankedAt": now()}
        await repo.update("resumes", {"_id": rid}, {"match": result, "matchStatus": "Done"})
    except Exception as e:
        if isinstance(e, HTTPException):
            reason = e.detail
        elif isinstance(e, ValueError):
            reason = str(e)
        else:
            log.exception("ranking %s failed", rid)
            reason = "Ranking failed unexpectedly. Try again."
        await repo.update("resumes", {"_id": rid}, {"matchStatus": "Failed", "matchError": reason})


async def counts(refs: list[str]) -> dict[str, dict]:
    """ref -> {"evaluated", "shortlisted", "stage"} for the JD screens. `stage` is how far the job's resumes have got."""
    ranked = {"$gt": ["$match.score", -1]}  # false when there is no score
    shortlisted = {"$and": [{"$gt": ["$match.score", SHORTLIST_ABOVE]}, {"$eq": ["$match.mandatory", "Pass"]}]}
    formatted = {"$and": [{"$eq": ["$selected", True]}, {"$eq": ["$formatStatus", "Done"]}]}
    total = lambda test: {"$sum": {"$cond": [test, 1, 0]}}
    rows = await repo.aggregate("resumes", [
        {"$match": {"jd": {"$in": refs}}},
        {"$group": {"_id": "$jd", "evaluated": total(ranked), "shortlisted": total(shortlisted), "formatted": total(formatted)}},
    ])
    return {r["_id"]: {"evaluated": r["evaluated"], "shortlisted": r["shortlisted"],
                       "stage": "Formatted" if r["formatted"] else "Ranked" if r["evaluated"] else "Resumes uploaded"} for r in rows}


# ---------- API ----------

def _out(r: dict, key: str) -> dict:
    m = r["match"]
    return {**{k: m[k] for k in ("score", "scores", "mandatory", "evidence", "gaps", "confidence")},
            "jdId": r["jd"], "candidateId": r["ref"], "stale": m["key"] != key, "selected": r.get("selected", False), "candidate": resume_parse.public(r)}


@router.get("/{jd}")
async def ranked(jd: str):
    """shortcut: every result for the job in one answer (batches are ~100). Page it when a job gets many more."""
    j = await access.jd(jd)
    key = scoring.fingerprint(j)
    rows = await repo.find("resumes", {"jd": jd, "status": "Parsed"})
    items = sorted((_out(r, key) for r in rows if r.get("match")), key=lambda m: (GROUP[m["mandatory"]], -m["score"]))
    return {
        "items": items,
        "pending": await repo.count("resumes", {"jd": jd, "$or": [{"status": {"$in": ["Uploaded", "Parsing"]}},
                                                                {"matchStatus": {"$in": ["Queued", "Scoring"]}}]}),
        "failed": [{"id": r["ref"], "name": r["name"], "error": r.get("matchError", "")} for r in rows if r.get("matchStatus") == "Failed"],
        "unranked": sum(not r.get("matchStatus") for r in rows),
        "stale": sum(m["stale"] for m in items),
    }


@router.get("/{jd}/{ref}")
async def one(jd: str, ref: str):
    j = await access.jd(jd)
    r = await repo.find_one("resumes", {"jd": jd, "ref": ref})
    if not r or not r.get("match"):
        raise HTTPException(404, "This candidate has not been ranked for this job")
    return _out(r, scoring.fingerprint(j)) | {"text": r.get("text", "")}


class Selection(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    selected: bool


@router.post("/{jd}/selection")
async def select(jd: str, body: Selection):
    """The recruiter's pick for the next step. Only ranked resumes of this job can be picked."""
    j = await access.jd(jd)
    query = {"jd": jd, "ref": {"$in": body.ids}, "match": {"$exists": True}}
    updated = await repo.update_many("resumes", query, {"selected": body.selected})
    await audit("match.select" if body.selected else "match.unselect", "jd", j["_id"], {"resumes": body.ids})
    if updated:
        await worked_on(jd)
    return {"updated": updated}


@router.post("/{jd}/run")
async def run_matching(jd: str):
    j = await access.jd(jd)
    if j["status"] != "Active":
        raise HTTPException(409, "Activate this JD before matching")
    queued = await run(j)
    await audit("match.run", "jd", j["_id"], {"queued": queued})
    if queued:
        await worked_on(jd)
    return {"queued": queued}
