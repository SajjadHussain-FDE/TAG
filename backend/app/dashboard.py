"""Read-only views over what the caller may see: the pipeline board and the dashboard. Everything is filtered by access.py, so a recruiter's
numbers are their own, a manager's their scope's, an admin's the whole tenant's."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends

from . import access, repo, workflow
from .auth import Principal, get_principal
from .db import ser
from . import jobs as jobs_mod
from . import tasks as tasks_mod

router = APIRouter(prefix="/api", dependencies=[Depends(get_principal)])
BOARD_LIMIT = 500


async def _stage_counts(f: dict) -> dict[str, int]:
    rows = await repo.aggregate("candidates", [{"$match": f}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])
    return {r["_id"]: r["n"] for r in rows}


@router.get("/pipeline")
async def pipeline(job_id: str | None = None):
    """One column per stage (in the tenant's order), with counts and up to 500 candidate cards, most recently moved first."""
    f = {**({"job_id": job_id} if job_id else {}), **await access.candidate_filter()}
    counts = await _stage_counts(f)
    rows = await repo.find("candidates", f, ("stage_changed_at", -1), BOARD_LIMIT)
    cards = [{k: c.get(k) for k in ("_id", "name", "role", "job_id", "owner_member_id", "status", "stage_changed_at")} for c in rows]
    return {
        "stages": [{**s, "count": counts.get(s["key"], 0), "candidates": [ser(c) for c in cards if c["status"] == s["key"]]} for s in await workflow.stages()],
        "total": sum(counts.values()), "truncated": sum(counts.values()) > BOARD_LIMIT,
    }


@router.get("/dashboard")
async def dashboard(p: Principal = Depends(get_principal)):
    flt = await access.candidate_filter()
    by_stage = await _stage_counts(flt)
    open_jobs = await repo.find("jobs", {**await access.job_filter(), "status": {"$in": ["open", "on_hold"]}}, ("created_at", -1), 50)
    counts = await jobs_mod.by_stage([j["_id"] for j in open_jobs])
    t, tf = tasks_mod.local_now(), await tasks_mod.task_filter()
    soon = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    ids = await access.visible_candidate_ids()
    iv = {"status": {"$in": ["scheduled", "rescheduled"]}, "starts_at": {"$lt": t}, **({} if ids is None else {"candidate_id": {"$in": ids}})}
    return {
        "candidates": {"total": sum(by_stage.values()), "by_stage": by_stage},
        "jobs": [{**{k: j.get(k) for k in ("title", "client_name", "status")}, "id": j["_id"], "by_stage": counts.get(j["_id"], {}),
                  "total": sum(counts.get(j["_id"], {}).values())} for j in open_jobs],
        "pending": {
            "overdue_tasks": await repo.count("tasks", {**tf, "status": "open", "due_at": {"$lt": t}}),
            "tasks_due_soon": await repo.count("tasks", {**tf, "status": "open", "due_at": {"$gte": t, "$lt": soon}}),
            "interviews_awaiting_feedback": await repo.count("interviews", iv | {"result": None}),
            "unassigned_candidates": await repo.count("candidates", {"$and": [flt, {"owner_member_id": None}]}) if p.can("candidates.assign") else 0,
        },
    }
