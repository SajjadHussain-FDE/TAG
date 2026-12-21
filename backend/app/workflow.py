"""The candidate pipeline is a per-tenant, editable list of stages (kept in the tenant's org_settings doc). A candidate's `status` is a stage key.
Any stage may follow any other; every move is logged. The defaults reuse the original status keys so existing data needs no change."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from . import repo, tenancy
from .activity import audit, log_activity
from .auth import get_principal, require_cap
from .db import now

DEFAULT_STAGES = [
    {"key": "applied", "label": "Sourced", "kind": "active"}, {"key": "screening", "label": "Screening", "kind": "active"},
    {"key": "submitted", "label": "Submitted to client", "kind": "active"}, {"key": "approved", "label": "Client approved", "kind": "active"},
    {"key": "interview", "label": "Interview", "kind": "active"}, {"key": "selected", "label": "Selected", "kind": "active"},
    {"key": "offer", "label": "Offer", "kind": "active"}, {"key": "onboarding", "label": "Joining", "kind": "active"},
    {"key": "hired", "label": "Joined", "kind": "won"}, {"key": "rejected", "label": "Rejected", "kind": "lost"},
]
router = APIRouter(prefix="/api/workflow", dependencies=[Depends(get_principal)])


async def stages() -> list[dict]:
    s = await repo.get("org_settings", f"{tenancy.require_tenant()}-settings")
    return (s or {}).get("stages") or DEFAULT_STAGES


async def keys() -> list[str]:
    return [s["key"] for s in await stages()]


async def require_stage(key: str) -> None:
    if key not in await keys():
        raise HTTPException(422, "Unknown stage")


async def move_stage(c: dict, to: str) -> None:
    """The one place a candidate changes stage (API and agent): writes the stage and a typed history entry."""
    await repo.update("candidates", {"_id": c["_id"]}, {"status": to, "stage_changed_at": now()})
    await log_activity(c["_id"], f"Status {c['status']} -> {to}", "stage", {"from": c["status"], "to": to})


class StageIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,29}$")
    label: str = Field(min_length=1, max_length=40)
    kind: Literal["active", "won", "lost"]


class WorkflowIn(BaseModel):
    stages: list[StageIn] = Field(min_length=2, max_length=30)


@router.get("")
async def get_workflow():
    return {"stages": await stages()}


@router.put("", dependencies=[Depends(require_cap("org.manage"))])
async def put_workflow(body: WorkflowIn):
    new = [s.model_dump() for s in body.stages]
    ks = [s["key"] for s in new]
    if len(set(ks)) != len(ks):
        raise HTTPException(422, "Stage keys must be unique")
    if not {"won", "lost"} <= {s["kind"] for s in new} or new[0]["kind"] != "active":
        raise HTTPException(422, "Need a first 'active' stage, at least one 'won' and one 'lost' stage")
    in_use = {k: n for k in {s["key"] for s in await stages()} - set(ks) if (n := await repo.count("candidates", {"status": k}))}
    if in_use:
        raise HTTPException(409, f"Stages still in use by candidates: {in_use}")  # moving them first is the admin's call
    sid = f"{tenancy.require_tenant()}-settings"
    if await repo.get("org_settings", sid):
        await repo.update("org_settings", {"_id": sid}, {"stages": new})
    else:
        await repo.insert("org_settings", {"_id": sid, "stages": new})
    await audit("workflow.update", "org_settings", sid, {"stages": ks})
    return {"stages": new}
