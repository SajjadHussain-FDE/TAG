"""Tenant Admin API. Everything goes through repo, so it can only ever see/modify the caller's own tenant;
another tenant's membership id is simply "not found" (404). Platform-level operations are NOT here (see scripts/platform.py)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import members, org, repo, tenancy
from .activity import audit
from .auth import require_role
from .db import ser
from .paging import PageParams, envelope

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_role("tenant_admin"))])

Role = Literal["tenant_admin", "manager", "recruiter"]


class InviteIn(BaseModel):
    email: str
    name: str = ""
    role: Role = "recruiter"


class RoleIn(BaseModel):
    role: Role


async def _member(mid: str) -> dict:
    m = await repo.get("memberships", mid)  # scoped: other tenants' ids don't exist here
    if not m:
        raise HTTPException(404, "Member not found")
    return m


async def _keep_an_admin(m: dict) -> None:
    """A tenant must always have at least one active admin who can manage it."""
    if m["role"] == "tenant_admin" and m["status"] == "active" and await repo.count("memberships", {"role": "tenant_admin", "status": "active"}) <= 1:
        raise HTTPException(409, "A tenant must keep at least one active Tenant Admin")


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def _row(m: dict, u: dict | None) -> dict:
    return {
        "id": m["_id"], "user_id": m["user_id"], "email": u["email"] if u else None, "name": u["name"] if u else None,
        "role": m["role"], "status": m["status"], "last_login_at": _iso(m.get("last_login_at")),
        "created_at": _iso(m.get("created_at")), "invite_expires_at": _iso(m.get("invite_expires_at")),
    }


@router.get("/members")
async def list_members(p: PageParams = Depends()):
    rows = await repo.find("memberships", sort=("created_at", 1), limit=p.limit, skip=p.skip)
    users = {u["_id"]: u for u in await repo.find("users", {"_id": {"$in": [m["user_id"] for m in rows]}})}  # ids come from OUR memberships
    return envelope([_row(m, users.get(m["user_id"])) for m in rows], await repo.count("memberships"), p)


@router.post("/members/invite", status_code=201)
async def invite(body: InviteIn):
    if "@" not in body.email:
        raise HTTPException(422, "A valid email is required")
    token = await members.invite_member(tenancy.require_tenant(), body.email, body.name, body.role, invited_by=tenancy.current_actor.get())
    if token is None:
        raise HTTPException(409, "That person is already a member of this team")
    u = await repo.find_one("users", {"email": body.email.strip().lower()})
    m = await repo.find_one("memberships", {"user_id": u["_id"]})
    await audit("member.invite", "membership", m["_id"], {"role": body.role})
    return {**_row(m, u), "invite_token": token}  # shown once; email delivery is simulated app-wide


@router.patch("/members/{mid}")
async def set_role(mid: str, body: RoleIn):
    m = await _member(mid)
    if body.role != "tenant_admin":
        await _keep_an_admin(m)
    if body.role == "manager" and m["status"] != "active":
        raise HTTPException(409, "Only active members can be made Manager")
    await repo.update("memberships", {"_id": mid}, {"role": body.role})
    await audit("member.role", "membership", mid, {"from": m["role"], "to": body.role})
    return {"ok": True}


@router.post("/members/{mid}/deactivate")
async def deactivate(mid: str):
    m = await _member(mid)
    if m["status"] != "active":
        raise HTTPException(409, "Only active members can be deactivated (remove a pending invite instead)")
    await _keep_an_admin(m)
    await repo.update("memberships", {"_id": mid}, {"status": "deactivated"})
    await audit("member.deactivate", "membership", mid)
    return {"ok": True}


@router.post("/members/{mid}/reactivate")
async def reactivate(mid: str):
    m = await _member(mid)
    if m["status"] != "deactivated":
        raise HTTPException(409, "Only deactivated members can be reactivated")
    await repo.update("memberships", {"_id": mid}, {"status": "active"})
    await audit("member.reactivate", "membership", mid)
    return {"ok": True}


@router.delete("/members/{mid}")
async def remove(mid: str):
    m = await _member(mid)
    await _keep_an_admin(m)
    await repo.delete("memberships", {"_id": mid})
    await org.release_member(mid)
    await audit("member.remove", "membership", mid, {"user_id": m["user_id"], "was": m["status"]})
    return {"ok": True}


@router.get("/members/{mid}/activity")
async def member_activity(mid: str, p: PageParams = Depends()):
    """What this member did in THIS tenant: candidate timeline entries + audit log entries they caused."""
    m = await _member(mid)
    q = {"actor_id": m["user_id"]}
    acts = await repo.find("activities", q, ("created_at", -1), p.limit, p.skip)
    audits = await repo.find("audit_log", q, ("at", -1), p.limit, p.skip)
    return {
        "last_login_at": _iso(m.get("last_login_at")),
        "activities": envelope([ser(a) for a in acts], await repo.count("activities", q), p),
        "audit": envelope([ser(a) for a in audits], await repo.count("audit_log", q), p),
    }
