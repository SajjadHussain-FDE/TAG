"""Organisation structure: flat teams, reporting lines (a member may have several managers), the tenant's visibility policy, and workload.
Roles, reporting, team membership and ownership are four independent things (see access.py). Rows are ended (`active=False`), never
deleted, and candidates/jobs never point at them, so restructuring cannot rewrite history. Everything goes through repo, so another
tenant's ids are simply "not found"."""
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import access, repo, tasks, tenancy
from .activity import audit
from .auth import require_cap, get_principal
from .db import new_id, now

router = APIRouter(prefix="/api/org", dependencies=[Depends(get_principal)])
admin_only = Depends(require_cap("org.manage"))


class SettingsIn(BaseModel):
    visibility_policy: Literal["scoped", "open"]


class TeamIn(BaseModel):
    name: str


class TeamPatch(BaseModel):
    name: str | None = None
    status: Literal["active", "archived"] | None = None


class TeamRoleIn(BaseModel):
    team_role: Literal["lead", "member"] = "member"


class ReportingIn(BaseModel):
    manager_ids: list[str]  # the member's complete, current set of managers (empty = reports to nobody)


async def _member(mid: str) -> dict:
    m = await repo.find_one("memberships", {"_id": mid, "status": "active"})  # eligible = active member of THIS tenant
    if not m:
        raise HTTPException(404, "Member not found")
    return m


async def _team(tid: str) -> dict:
    t = await repo.get("teams", tid)
    if not t:
        raise HTTPException(404, "Team not found")
    return t


@router.get("/settings")
async def get_settings():
    return {"visibility_policy": await access.policy()}


@router.put("/settings", dependencies=[admin_only])
async def put_settings(body: SettingsIn):
    sid = f"{tenancy.require_tenant()}-settings"
    if await repo.get("org_settings", sid):
        await repo.update("org_settings", {"_id": sid}, body.model_dump())
    else:
        await repo.insert("org_settings", {"_id": sid, **body.model_dump()})
    await audit("org.settings", "org_settings", sid, body.model_dump())
    return body.model_dump()


# ---------- teams ----------

@router.post("/teams", status_code=201, dependencies=[admin_only])
async def create_team(body: TeamIn):
    if not body.name.strip():
        raise HTTPException(422, "A team needs a name")
    tid = await new_id("tm")
    await repo.insert("teams", {"_id": tid, "name": body.name.strip(), "status": "active", "created_at": now()})
    await audit("team.create", "team", tid, {"name": body.name.strip()})
    return {"id": tid}


@router.patch("/teams/{tid}", dependencies=[admin_only])
async def patch_team(tid: str, body: TeamPatch):
    await _team(tid)
    fields = {k: v.strip() if k == "name" else v for k, v in body.model_dump(exclude_none=True).items()}
    if fields.get("name") == "":
        raise HTTPException(422, "A team needs a name")
    if fields:
        await repo.update("teams", {"_id": tid}, fields)
        await audit("team.update", "team", tid, fields)  # archiving keeps the rows; nothing owned by its members moves
    return {"ok": True}


@router.put("/teams/{tid}/members/{mid}", dependencies=[admin_only])
async def set_team_member(tid: str, mid: str, body: TeamRoleIn):
    if (await _team(tid))["status"] != "active":
        raise HTTPException(409, "Team is archived")
    await _member(mid)
    row = await repo.find_one("team_members", {"team_id": tid, "member_id": mid, "active": True})
    if row:
        await repo.update("team_members", {"_id": row["_id"]}, {"team_role": body.team_role})
    else:
        await repo.insert("team_members", {"_id": await new_id("tmb"), "team_id": tid, "member_id": mid, "team_role": body.team_role,
                                           "active": True, "started_at": now(), "ended_at": None})
    await audit("team.member", "team", tid, {"member_id": mid, "team_role": body.team_role})
    return {"ok": True}


@router.delete("/teams/{tid}/members/{mid}", dependencies=[admin_only])
async def remove_team_member(tid: str, mid: str):
    await _team(tid)
    if not await repo.update("team_members", {"team_id": tid, "member_id": mid, "active": True}, {"active": False, "ended_at": now()}):
        raise HTTPException(404, "Not a member of this team")
    await audit("team.member_end", "team", tid, {"member_id": mid})
    return {"ok": True}


# ---------- reporting lines ----------

@router.put("/members/{mid}/reporting", dependencies=[admin_only])
async def set_reporting(mid: str, body: ReportingIn):
    await _member(mid)
    wanted = set(body.manager_ids)
    if mid in wanted:
        raise HTTPException(422, "A member cannot report to themselves")
    for x in wanted:
        await _member(x)
    lines = await repo.find("reporting_lines", {"active": True})
    below, todo = set(), [mid]  # everyone who (transitively) reports to mid; none of them may become mid's manager
    while todo:
        cur = todo.pop()
        for r in lines:
            if r["manager_id"] == cur and r["member_id"] not in below:
                below.add(r["member_id"])
                todo.append(r["member_id"])
    if wanted & below:
        raise HTTPException(409, "That would create a reporting loop")
    have = {r["manager_id"]: r for r in lines if r["member_id"] == mid}
    for x in set(have) - wanted:
        await repo.update("reporting_lines", {"_id": have[x]["_id"]}, {"active": False, "ended_at": now()})
    for x in wanted - set(have):
        await repo.insert("reporting_lines", {"_id": await new_id("rl"), "member_id": mid, "manager_id": x, "active": True,
                                              "started_at": now(), "ended_at": None})
    await audit("reporting.set", "membership", mid, {"manager_ids": sorted(wanted)})
    return {"ok": True}


# ---------- reading the structure (scoped to what the caller may see) ----------

async def _people(s: access.Scope) -> list[dict]:
    ms = await repo.find("memberships", {"status": "active"} if s.everything else {"status": "active", "_id": {"$in": sorted(s.members)}})
    users = {u["_id"]: u for u in await repo.find("users", {"_id": {"$in": [m["user_id"] for m in ms]}})}
    return [{"id": m["_id"], "user_id": m["user_id"], "name": users[m["user_id"]]["name"], "email": users[m["user_id"]]["email"], "role": m["role"]} for m in ms]


@router.get("/people")
async def people():
    """Who the caller can hand work to or look at (for dropdowns)."""
    return [{k: v for k, v in p.items() if k != "user_id"} for p in await _people(await access.scope())]


@router.get("/tree")
async def tree():
    s = await access.scope()
    teams = await repo.find("teams") if s.everything else await repo.find("teams", {"_id": {"$in": sorted(s.my_teams)}})
    rows = await repo.find("team_members", {"team_id": {"$in": [t["_id"] for t in teams]}, "active": True})
    lines = await repo.find("reporting_lines", {"active": True} if s.everything else {"active": True, "member_id": {"$in": sorted(s.members)}})
    return {
        "teams": [{"id": t["_id"], "name": t["name"], "status": t["status"],
                   "members": [{"member_id": r["member_id"], "team_role": r["team_role"]} for r in rows if r["team_id"] == t["_id"]]} for t in teams],
        "reporting": [{"member_id": r["member_id"], "manager_id": r["manager_id"]} for r in lines],
    }


@router.get("/workload", dependencies=[Depends(require_cap("workload.view"))])
async def workload():
    """Per member in scope: candidates by status, open jobs, activity in the last 30 days. Pipeline and activity counts only."""
    s = await access.scope()
    ppl = await _people(s)
    cand = await repo.aggregate("candidates", [{"$match": await access.candidate_filter()}, {"$group": {"_id": {"o": "$owner_member_id", "s": "$status"}, "n": {"$sum": 1}}}])
    jobs = await repo.aggregate("jobs", [{"$match": {"status": "open"}}, {"$group": {"_id": "$owner_member_id", "n": {"$sum": 1}}}])
    acts = await repo.aggregate("activities", [{"$match": {"created_at": {"$gte": now() - timedelta(days=30)}}}, {"$group": {"_id": "$actor_id", "n": {"$sum": 1}}}])
    tk = await repo.aggregate("tasks", [{"$match": {"status": "open"}}, {"$group": {"_id": "$assignee_member_id", "open": {"$sum": 1},
                                                                                "overdue": {"$sum": {"$cond": [{"$lt": ["$due_at", tasks.local_now()]}, 1, 0]}}}}])
    task_n = {r["_id"]: r for r in tk}
    by_status: dict[str | None, dict] = {}
    for r in cand:
        by_status.setdefault(r["_id"]["o"], {})[r["_id"]["s"]] = r["n"]
    open_jobs, active = {r["_id"]: r["n"] for r in jobs}, {r["_id"]: r["n"] for r in acts}  # activities carry the USER id, ownership the membership id
    return {
        "members": [{"member_id": p["id"], "name": p["name"], "role": p["role"], "candidates": by_status.get(p["id"], {}),
                     "open_jobs": open_jobs.get(p["id"], 0), "open_tasks": task_n.get(p["id"], {}).get("open", 0),
                     "overdue_tasks": task_n.get(p["id"], {}).get("overdue", 0), "activities_30d": active.get(p["user_id"], 0)} for p in ppl],
        "unassigned": by_status.get(None, {}),
    }


async def release_member(mid: str) -> None:
    """A membership is being hard-removed: end its structure rows and return its work to the unassigned pool (with history)."""
    t = now()
    gone = {"active": False, "ended_at": t}
    await repo.update_many("team_members", {"member_id": mid, "active": True}, gone)
    await repo.update_many("reporting_lines", {"member_id": mid, "active": True}, gone)
    await repo.update_many("reporting_lines", {"manager_id": mid, "active": True}, gone)
    await repo.update_many("job_distributions", {"member_id": mid, "active": True}, gone)
    for coll, kind in (("candidates", "candidate"), ("jobs", "job")):
        ids = [x["_id"] for x in await repo.find(coll, {"owner_member_id": mid})]
        await repo.update_many(coll, {"_id": {"$in": ids}}, {"owner_member_id": None})
        for i in ids:
            await access.record_assignment(kind, i, None)
