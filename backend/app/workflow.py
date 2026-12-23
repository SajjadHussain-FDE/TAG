"""The candidate pipeline is a per-tenant, editable list of stages (kept in the tenant's org_settings doc). A candidate's `status` is a stage key.
Any stage may follow any other; every move is logged. The defaults reuse the original status keys so existing data needs no change."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from . import repo, tenancy
from .activity import audit, log_activity
from .auth import get_principal, require_cap
from .db import new_id, now

DEFAULT_STAGES = [
    {"key": "applied", "label": "Sourced", "kind": "active", "goal": "Get the candidate interested and collect their resume.",
     "exit": "The candidate replied interested and shared a resume."},
    {"key": "screening", "label": "Screening", "kind": "active", "goal": "Learn notice period, expected CTC and current location; check fit.",
     "exit": "Notice period, expected CTC and location are known and the candidate fits the role."},
    {"key": "submitted", "label": "Submitted to client", "kind": "active", "goal": "Wait for the client's decision on the profile.",
     "exit": "The client has given feedback on the profile."},
    {"key": "approved", "label": "Client approved", "kind": "active", "goal": "Arrange the interview with the candidate.",
     "exit": "The candidate confirmed an interview slot."},
    {"key": "interview", "label": "Interview", "kind": "active", "goal": "Run the interview and collect the result.",
     "exit": "The interview happened and the client gave an outcome."},
    {"key": "selected", "label": "Selected", "kind": "active", "goal": "Prepare the offer.", "exit": "The offer is ready to send."},
    {"key": "offer", "label": "Offer", "kind": "active", "goal": "Get the offer accepted.", "exit": "The candidate accepted the offer."},
    {"key": "onboarding", "label": "Joining", "kind": "active", "goal": "Collect joining documents and complete the onboarding checklist.",
     "exit": "All documents are received and the candidate has joined."},
    {"key": "hired", "label": "Joined", "kind": "won"}, {"key": "rejected", "label": "Rejected", "kind": "lost"},
]
# Tools a stage may allow the agent to use (the outward-facing ones; read-only and bookkeeping tools are always available).
STAGE_ACTIONS = ["send_email", "draft_outreach", "schedule_interview", "reschedule_interview", "request_documents", "notify_hiring_manager"]
router = APIRouter(prefix="/api/workflow", dependencies=[Depends(get_principal)])


async def stages(flow_id: str | None = None) -> list[dict]:
    """The stages of a saved flow, or (no flow / unknown flow) the company default."""
    if flow_id and (f := await repo.get("flows", flow_id)):
        return f["stages"]
    s = await repo.get("org_settings", f"{tenancy.require_tenant()}-settings")
    return (s or {}).get("stages") or DEFAULT_STAGES


async def keys(flow_id: str | None = None) -> list[str]:
    return [s["key"] for s in await stages(flow_id)]


async def require_stage(key: str, flow_id: str | None = None) -> None:
    if key not in await keys(flow_id):
        raise HTTPException(422, "Unknown stage")


async def flow_of(c: dict) -> str | None:
    """A candidate follows its job's flow; no job (or a job on the default) means the company default."""
    j = await repo.get("jobs", c.get("job_id")) if c.get("job_id") else None
    return j.get("flow_id") if j else None


async def ref(fid: str | None) -> str | None:
    """Validate a flow reference from a client/job: "default" or empty means the company default (stored as null)."""
    if fid in (None, "", "default"):
        return None
    if not await repo.get("flows", fid):
        raise HTTPException(422, "Unknown flow")
    return fid


async def all_stages() -> list[dict]:
    """Every stage of every flow, default first, one entry per key (for views that span jobs)."""
    out = {s["key"]: s for s in await stages()}
    for f in await repo.find("flows"):
        for s in f["stages"]:
            out.setdefault(s["key"], s)
    return list(out.values())


def allowed_next(stages: list[dict], key: str) -> list[str]:
    """Where a candidate on `key` may go: the stage's own `next` list, else the following active stage; a 'lost' stage is always allowed."""
    ks = [s["key"] for s in stages]
    if key not in ks:
        return []
    cur = stages[ks.index(key)]
    if cur["kind"] != "active":
        return []
    nxt = [k for k in cur.get("next") or [] if k in ks]
    if not nxt and (n := ks.index(key) + 1) < len(ks) and stages[n]["kind"] != "lost":
        nxt = [ks[n]]
    return [*nxt, *(s["key"] for s in stages if s["kind"] == "lost" and s["key"] not in nxt)]


async def playbook(c: dict) -> dict:
    """The candidate's own flow, their current stage's rules and where they may go next."""
    fid = await flow_of(c)
    f = await repo.get("flows", fid) if fid else None
    ss = await stages(fid)
    cur = next((s for s in ss if s["key"] == c["status"]), None)
    return {"flow": f["name"] if f else "Company default", "stages": ss, "current": cur, "next": allowed_next(ss, c["status"])}


async def move_stage(c: dict, to: str) -> None:
    """The one place a candidate changes stage (API and agent): writes the stage and a typed history entry."""
    await repo.update("candidates", {"_id": c["_id"]}, {"status": to, "stage_changed_at": now()})
    await log_activity(c["_id"], f"Status {c['status']} -> {to}", "stage", {"from": c["status"], "to": to})


class StageIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,29}$")
    label: str = Field(min_length=1, max_length=40)
    kind: Literal["active", "won", "lost"]
    goal: str = Field("", max_length=300)  # what the agent should achieve in this stage
    exit: str = Field("", max_length=300)  # plain-language "done" criteria
    actions: list[str] = []  # outward tools the agent may use here (empty = no restriction)
    next: list[str] = []  # stages that may follow (empty = the following stage, or a lost stage)


class WorkflowIn(BaseModel):
    stages: list[StageIn] = Field(min_length=2, max_length=30)


class FlowIn(WorkflowIn):
    name: str = Field(min_length=1, max_length=60)


@router.get("")
async def get_workflow():
    return {"stages": await stages()}


def _checked(body: WorkflowIn) -> list[dict]:
    new = [s.model_dump() for s in body.stages]
    ks = [s["key"] for s in new]
    if len(set(ks)) != len(ks):
        raise HTTPException(422, "Stage keys must be unique")
    if not {"won", "lost"} <= {s["kind"] for s in new} or new[0]["kind"] != "active":
        raise HTTPException(422, "Need a first 'active' stage, at least one 'won' and one 'lost' stage")
    for s in new:
        if bad := [a for a in s["actions"] if a not in STAGE_ACTIONS]:
            raise HTTPException(422, f"Unknown action(s) on stage '{s['key']}': {bad}")
        if bad := [k for k in s["next"] if k not in ks or k == s["key"]]:
            raise HTTPException(422, f"Stage '{s['key']}' has invalid next stage(s): {bad}")
    return new


async def _flow_job_ids(flow_id: str | None) -> list[str]:
    return [j["_id"] for j in await repo.find("jobs", {"flow_id": flow_id} if flow_id else {"flow_id": {"$in": [None, ""]}})]


async def _in_use(flow_id: str | None, removed: set[str]) -> dict[str, int]:
    """Candidates still on stages that are being removed from this flow (the default flow also covers candidates with no job)."""
    where = {"job_id": {"$in": await _flow_job_ids(flow_id)}}
    if not flow_id:
        where = {"$or": [where, {"job_id": None}]}
    return {k: n for k in removed if (n := await repo.count("candidates", {**where, "status": k}))}


@router.put("", dependencies=[Depends(require_cap("org.manage"))])
async def put_workflow(body: WorkflowIn):
    new = _checked(body)
    if in_use := await _in_use(None, {s["key"] for s in await stages()} - {s["key"] for s in new}):
        raise HTTPException(409, f"Stages still in use by candidates: {in_use}")  # moving them first is the admin's call
    sid = f"{tenancy.require_tenant()}-settings"
    if await repo.get("org_settings", sid):
        await repo.update("org_settings", {"_id": sid}, {"stages": new})
    else:
        await repo.insert("org_settings", {"_id": sid, "stages": new})
    await audit("workflow.update", "org_settings", sid, {"stages": [s["key"] for s in new]})
    return {"stages": new}


# ---------- reusable flows: designed once by a manager, assigned to clients (default) and jobs (override) ----------

@router.get("/flows")
async def list_flows():
    clients, jobs = await repo.find("clients"), await repo.find("jobs")
    default = {"id": "default", "name": "Company default", "stages": await stages()}
    rows = [default, *({"id": f["_id"], "name": f["name"], "stages": f["stages"]} for f in await repo.find("flows", sort=("name", 1)))]
    return [{**r, "clients": sum((c.get("default_flow_id") or "default") == r["id"] for c in clients),
             "jobs": sum((j.get("flow_id") or "default") == r["id"] for j in jobs)} for r in rows]


@router.post("/flows", status_code=201, dependencies=[Depends(require_cap("jobs.manage"))])
async def create_flow(body: FlowIn):
    fid = await new_id("fl")
    await repo.insert("flows", {"_id": fid, "name": body.name.strip(), "stages": _checked(body), "created_at": now()})
    await audit("flow.create", "flow", fid, {"name": body.name})
    return {"id": fid}


async def _flow(fid: str) -> dict:
    f = await repo.get("flows", fid)
    if not f:
        raise HTTPException(404, "Flow not found")
    return f


@router.put("/flows/{fid}", dependencies=[Depends(require_cap("jobs.manage"))])
async def put_flow(fid: str, body: FlowIn):
    old, new = await _flow(fid), _checked(body)
    if in_use := await _in_use(fid, {s["key"] for s in old["stages"]} - {s["key"] for s in new}):
        raise HTTPException(409, f"Stages still in use by candidates: {in_use}")
    await repo.update("flows", {"_id": fid}, {"name": body.name.strip(), "stages": new})
    await audit("flow.update", "flow", fid, {"stages": [s["key"] for s in new]})
    return {"ok": True}


@router.delete("/flows/{fid}", dependencies=[Depends(require_cap("jobs.manage"))])
async def delete_flow(fid: str):
    await _flow(fid)
    if await repo.count("jobs", {"flow_id": fid}) or await repo.count("clients", {"default_flow_id": fid}):
        raise HTTPException(409, "This flow is still used by a client or a job")
    await repo.delete("flows", {"_id": fid})
    await audit("flow.delete", "flow", fid, {})
    return {"ok": True}
