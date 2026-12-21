"""Users (global) and memberships (tenant-owned): who belongs to which company, with which role.
Shared by the platform CLI, the migration and (later) the Tenant Admin API."""
import hashlib
import secrets
from datetime import timedelta

from . import repo
from .db import new_global_id, new_id, now

ROLES = ("tenant_admin", "manager", "recruiter")
INVITE_DAYS = 7


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()  # high-entropy random token, so a fast hash is fine


async def invite_member(tenant_id: str, email: str, name: str, role: str, invited_by: str | None = None) -> str | None:
    """Create the user if new, plus an 'invited' membership in `tenant_id`.
    Returns the raw single-use invite token (shown once, only its hash is stored), or None if already a member."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    email = email.strip().lower()
    user = await repo.find_one("users", {"email": email})
    if not user:
        user = {
            "_id": await new_global_id("u"), "email": email, "name": name.strip() or email, "password_hash": None,
            "status": "active", "last_login_at": None, "created_at": now(),
        }
        await repo.insert("users", user)
    with repo.tenant_context(tenant_id, actor=invited_by):
        if await repo.find_one("memberships", {"user_id": user["_id"]}):
            return None
        token = secrets.token_urlsafe(32)
        await repo.insert(
            "memberships",
            {
                "_id": await new_id("mb"), "user_id": user["_id"], "role": role, "status": "invited",
                "invite_token_hash": hash_token(token), "invite_expires_at": now() + timedelta(days=INVITE_DAYS),
                "invited_by": invited_by, "created_at": now(),
            },
        )
    return token
