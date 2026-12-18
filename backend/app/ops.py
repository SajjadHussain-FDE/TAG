"""Platform-level tenant operations, shared by the CLI (scripts/platform_admin.py) and the operator dashboard (app/operators.py).
Metadata only: names, statuses and counts. Nothing here reads candidates, messages or documents."""
import secrets
from datetime import timedelta

from . import repo
from .db import now
from .members import INVITE_DAYS, hash_token, invite_member
from .seed import seed
from .tenants import create_tenant

MEMBER_STATUSES = ("active", "invited", "deactivated")


async def create_company(name: str, admin_email: str, admin_name: str = "", demo: bool = False) -> tuple[dict, str]:
    """New tenant + its first Tenant Admin (invited). Returns (tenant, single-use invite token)."""
    if not name.strip() or "@" not in admin_email:
        raise ValueError("a tenant name and a valid admin email are required")
    tenant = await create_tenant(name)
    token = await invite_member(tenant["_id"], admin_email, admin_name, "tenant_admin")
    if demo:
        with repo.tenant_context(tenant["_id"]):
            await seed()
    return tenant, token


async def set_status(tenant_id: str, status: str) -> None:
    if not await repo.update("tenants", {"_id": tenant_id}, {"status": status}):
        raise ValueError(f"no such tenant: {tenant_id}")


async def _counts(tenant_id: str) -> dict:
    with repo.tenant_context(tenant_id):
        by = {s: await repo.count("memberships", {"status": s}) for s in MEMBER_STATUSES}
        return {"members": sum(by.values()), "members_by_status": by, "candidates": await repo.count("candidates")}


async def listing(limit: int | None = None, skip: int = 0) -> tuple[list[dict], int]:
    rows = [{**t, **await _counts(t["_id"])} for t in await repo.find("tenants", limit=limit, skip=skip)]
    return rows, await repo.count("tenants")


async def tenant_detail(tenant_id: str) -> dict | None:
    t = await repo.get("tenants", tenant_id)
    if not t:
        return None
    with repo.tenant_context(tenant_id):
        ms = await repo.find("memberships", sort=("created_at", 1))
    users = {u["_id"]: u for u in await repo.find("users", {"_id": {"$in": [m["user_id"] for m in ms]}})}
    members = [{
        "id": m["_id"], "email": users.get(m["user_id"], {}).get("email"), "name": users.get(m["user_id"], {}).get("name"),
        "role": m["role"], "status": m["status"], "last_login_at": m.get("last_login_at"), "invite_expires_at": m.get("invite_expires_at"),
    } for m in ms]
    return {**t, **await _counts(tenant_id), "members_list": members}


async def _new_invite_token(m: dict) -> str:
    token = secrets.token_urlsafe(32)
    with repo.tenant_context(m["tenant_id"]):
        await repo.update("memberships", {"_id": m["_id"]},
                          {"invite_token_hash": hash_token(token), "invite_expires_at": now() + timedelta(days=INVITE_DAYS)})
    return token  # the old token stops working


async def reissue_invite(email: str) -> str:
    """New token for a still-pending invite, found by email. Only 'invited' memberships qualify, so this never mints access to an active account."""
    user = await repo.find_one("users", {"email": email.strip().lower()})
    pending = await repo.find("memberships", {"user_id": user["_id"], "status": "invited"}) if user else []
    if len(pending) != 1:
        raise ValueError("no pending invite for that email" if not pending else "several pending invites; resolve by hand")
    return await _new_invite_token(pending[0])


async def reissue_invite_for(tenant_id: str, membership_id: str) -> str:
    """Dashboard version: only for a company's still-pending FIRST admin (stuck onboarding). Anything else would hand the operator a
    working login into a company that already runs itself, i.e. access to its data, so that company's own admin re-invites instead."""
    with repo.tenant_context(tenant_id):
        m = await repo.get("memberships", membership_id)
        has_admin = await repo.count("memberships", {"role": "tenant_admin", "status": "active"}) > 0
    if not m or m["status"] != "invited":
        raise ValueError("no pending invite for that member")
    if m["role"] != "tenant_admin" or has_admin:
        raise ValueError("this company already has an active admin: ask them to re-invite from their Team page")
    return await _new_invite_token(m)
