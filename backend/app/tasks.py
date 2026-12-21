"""Follow-up tasks: something a member has to do, optionally about a candidate and/or a job, with a due date.
Visible to the assignee, the creator, and anyone whose scope contains the assignee. Times are local wall-clock like the rest of the app."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import access, repo, tenancy
from .activity import log_activity
from .agent.tools import _valid_iso
from .auth import get_principal
from .db import new_id, now, ser
from .paging import PageParams, envelope

router = APIRouter(prefix="/api/tasks", dependencies=[Depends(get_principal)])


def local_now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M")


class TaskIn(BaseModel):
    title: str
    due_at: str
    candidate_id: str | None = None
    job_id: str | None = None
    assignee_member_id: str | None = None  # default: yourself


class TaskPatch(BaseModel):
    status: Literal["open", "done"] | None = None
    due_at: str | None = None
    title: str | None = None


async def task_filter() -> dict:
    s = await access.scope()
    return {} if s.everything else {"$or": [{"assignee_member_id": {"$in": sorted(s.members)}}, {"created_by": tenancy.current_actor.get()}]}


async def _rows(rows: list[dict]) -> list[dict]:
    """Add the assignee's name and (only if the caller may see that candidate) the candidate's name."""
    ms = {m["_id"]: m for m in await repo.find("memberships", {"_id": {"$in": list({r["assignee_member_id"] for r in rows})}})}
    users = {u["_id"]: u["name"] for u in await repo.find("users", {"_id": {"$in": [m["user_id"] for m in ms.values()]}})}
    cands = {c["_id"]: c["name"] for c in await repo.find("candidates", {"_id": {"$in": [r["candidate_id"] for r in rows if r.get("candidate_id")]}, **await access.candidate_filter()})}
    return [{**ser(r), "assignee_name": users.get(ms.get(r["assignee_member_id"], {}).get("user_id")), "candidate_name": cands.get(r.get("candidate_id"))} for r in rows]


@router.post("", status_code=201)
async def create_task(body: TaskIn):
    due = _valid_iso(body.due_at)
    if not body.title.strip() or not due:
        raise HTTPException(422, "A task needs a title and a due date like 2026-12-22 or 2026-12-22T14:00")
    c = await access.candidate(body.candidate_id) if body.candidate_id else None
    if body.candidate_id and not c:
        raise HTTPException(404, "Candidate not found")
    if body.job_id and not await repo.find_one("jobs", {"_id": body.job_id, **await access.job_filter()}):
        raise HTTPException(404, "Job not found")
    me = tenancy.current_member.get()[0]
    who = body.assignee_member_id or me
    if who != me and not await access.assignee(who):
        raise HTTPException(404, "Member not found")
    tid = await new_id("tk")
    await repo.insert("tasks", {"_id": tid, "title": body.title.strip(), "due_at": due, "candidate_id": body.candidate_id, "job_id": body.job_id,
                                "assignee_member_id": who, "status": "open", "created_by": tenancy.current_actor.get(), "created_at": now(), "done_at": None})
    if c:
        await log_activity(c["_id"], f"Follow-up task: {body.title.strip()} (due {due.replace('T', ' ')})", "task", {"task_id": tid})
    return {"id": tid}


@router.get("")
async def list_tasks(p: PageParams = Depends(), status: Literal["open", "done", "all"] = "open", mine: bool = False, overdue: bool = False):
    f = await task_filter()
    if status != "all":
        f["status"] = status
    if mine:
        f["assignee_member_id"] = tenancy.current_member.get()[0]
    if overdue:
        f |= {"status": "open", "due_at": {"$lt": local_now()}}
    rows = await repo.find("tasks", f, ("due_at", 1), p.limit, p.skip)
    return envelope(await _rows(rows), await repo.count("tasks", f), p)


@router.patch("/{tid}")
async def patch_task(tid: str, body: TaskPatch):
    t = await repo.find_one("tasks", {"_id": tid, **await task_filter()})
    if not t:
        raise HTTPException(404, "Task not found")
    fields = body.model_dump(exclude_none=True)
    if "due_at" in fields:
        fields["due_at"] = _valid_iso(fields["due_at"])
        if not fields["due_at"]:
            raise HTTPException(422, "due_at must be like 2026-12-22 or 2026-12-22T14:00")
    if fields.get("title") is not None and not fields["title"].strip():
        raise HTTPException(422, "A task needs a title")
    if "status" in fields:
        fields["done_at"] = now() if fields["status"] == "done" else None
    if fields:
        await repo.update("tasks", {"_id": tid}, fields)
        if t.get("candidate_id") and fields.get("status") == "done" and t["status"] != "done":
            await log_activity(t["candidate_id"], f"Completed task: {t['title']}", "task", {"task_id": tid})
    return {"ok": True}
