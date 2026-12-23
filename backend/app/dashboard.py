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
    """One column per stage (that job's flow, or every flow's stages when no job is chosen), with counts and up to 500 candidate cards, most recently moved first."""
    f = {**({"job_id": job_id} if job_id else {}), **await access.candidate_filter()}
    job = await repo.get("jobs", job_id) if job_id else None
    cols = await workflow.stages(job.get("flow_id")) if job else await workflow.all_stages()  # no job: every flow's stages, so nobody drops off the board
    counts = await _stage_counts(f)
    rows = await repo.find("candidates", f, ("stage_changed_at", -1), BOARD_LIMIT)
    cards = [{k: c.get(k) for k in ("_id", "name", "role", "job_id", "owner_member_id", "status", "stage_changed_at")} for c in rows]
    return {
        "stages": [{**s, "count": counts.get(s["key"], 0), "candidates": [ser(c) for c in cards if c["status"] == s["key"]]} for s in cols],
        "total": sum(counts.values()), "truncated": sum(counts.values()) > BOARD_LIMIT,
    }


async def _applicants(cands: list[dict], limit: int = 12) -> list[dict]:
    """The most recently moved candidates still in progress, each with where they are in THEIR job's flow (step n of m)."""
    jobs = {j["_id"]: j for j in await repo.find("jobs", {"_id": {"$in": list({c["job_id"] for c in cands if c.get("job_id")})}})}
    flows: dict[str | None, list[dict]] = {}
    out = []
    for c in cands:
        fid = (jobs.get(c.get("job_id")) or {}).get("flow_id")
        if fid not in flows:
            flows[fid] = await workflow.stages(fid)
        st = flows[fid]
        i = next((n for n, x in enumerate(st) if x["key"] == c["status"]), None)
        if i is None or st[i]["kind"] != "active":
            continue
        out.append({"id": c["_id"], "name": c["name"], "role": c.get("role", ""), "client_name": (jobs.get(c.get("job_id")) or {}).get("client_name", ""),
                    "status": c["status"], "stage_label": st[i]["label"], "step": sum(x["kind"] == "active" for x in st[:i + 1]), "steps": sum(x["kind"] == "active" for x in st) + 1,  # +1: the final Joined step
                    "stage_changed_at": c.get("stage_changed_at")})
        if len(out) == limit:
            break
    return out


@router.get("/dashboard")
async def dashboard(p: Principal = Depends(get_principal)):
    flt = await access.candidate_filter()
    by_stage = await _stage_counts(flt)
    open_jobs = await repo.find("jobs", {**await access.job_filter(), "status": {"$in": ["open", "on_hold"]}}, ("created_at", -1), 50)
    counts = await jobs_mod.by_stage([j["_id"] for j in open_jobs])
    t, tf = tasks_mod.local_now(), await tasks_mod.task_filter()
    soon = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    ids = await access.visible_candidate_ids()
    cands = await repo.find("candidates", flt, ("stage_changed_at", -1), BOARD_LIMIT)  # shortcut: the 500 most recently moved; upgrade to aggregation past that
    upcoming = await repo.find("interviews", {"candidate_id": {"$in": [c["_id"] for c in cands]}, "status": {"$in": ["scheduled", "rescheduled"]}, "starts_at": {"$gte": t}}, ("starts_at", 1), 1000)
    job_of = {c["_id"]: c.get("job_id") for c in cands}
    per_job_iv: dict[str, int] = {}
    for i in upcoming:
        per_job_iv[job_of[i["candidate_id"]]] = per_job_iv.get(job_of[i["candidate_id"]], 0) + 1
    week_end = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M")
    by_id = {c["_id"]: c for c in cands}
    iv = {"status": {"$in": ["scheduled", "rescheduled"]}, "starts_at": {"$lt": t}, **({} if ids is None else {"candidate_id": {"$in": ids}})}
    return {
        "candidates": {"total": sum(by_stage.values()), "by_stage": by_stage},
        "jobs": [{**{k: j.get(k) for k in ("title", "client_name", "status", "owner_member_id", "created_at")}, "id": j["_id"], "by_stage": counts.get(j["_id"], {}),
                  "total": sum(counts.get(j["_id"], {}).values()), "interviews": per_job_iv.get(j["_id"], 0), "flow_id": j.get("flow_id")} for j in open_jobs],
        "interviews": {"upcoming": len(upcoming), "week": [
            {"id": i["_id"], "starts_at": i["starts_at"], "duration_min": i.get("duration_min", 45), "round": i.get("round", ""), "mode": i.get("mode", ""),
             "candidate_id": i["candidate_id"], "candidate_name": by_id[i["candidate_id"]]["name"], "role": by_id[i["candidate_id"]].get("role", "")}
            for i in upcoming if i["starts_at"] < week_end][:50]},
        "applicants": await _applicants(cands),
        "pending": {
            "overdue_tasks": await repo.count("tasks", {**tf, "status": "open", "due_at": {"$lt": t}}),
            "tasks_due_soon": await repo.count("tasks", {**tf, "status": "open", "due_at": {"$gte": t, "$lt": soon}}),
            "interviews_awaiting_feedback": await repo.count("interviews", iv | {"result": None}),
            "unassigned_candidates": await repo.count("candidates", {"$and": [flt, {"owner_member_id": None}]}) if p.can("candidates.assign") else 0,
        },
    }
