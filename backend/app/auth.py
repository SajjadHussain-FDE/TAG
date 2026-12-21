"""Authentication. The tenant is NEVER read from the request: the JWT carries only the user id and a membership id, and
get_principal re-loads that membership from the DB on every request (so deactivation / suspension bite immediately),
then enters repo.tenant_context(...) for the rest of the request, including the AI agent's tool calls."""
from dataclasses import dataclass
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from . import repo
from .activity import audit
from .config import settings
from .db import now
from .members import hash_token
from .permissions import CAPS, can

MIN_PASSWORD = 10
_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("not-a-real-password")  # verified when the email is unknown, so timing doesn't reveal which emails exist
_UNAUTH = HTTPException(401, "Invalid credentials")
_SESSION = HTTPException(401, "Invalid or expired session", headers={"WWW-Authenticate": "Bearer"})


def _secret() -> str:
    if settings.jwt_secret:
        return settings.jwt_secret
    if settings.environment == "development":
        return "dev-insecure-secret-do-not-use-in-production-0123456789"
    raise RuntimeError("JWT_SECRET must be set when ENVIRONMENT is not 'development'")


def make_token(user_id: str, membership_id: str, ttl: timedelta | None = None) -> str:
    t = now()
    claims = {"sub": user_id, "mid": membership_id, "iat": t, "exp": t + (ttl if ttl is not None else timedelta(minutes=settings.jwt_ttl_minutes))}
    return jwt.encode(claims, _secret(), algorithm="HS256")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    membership_id: str
    role: str
    email: str
    name: str
    tenant_name: str

    def can(self, cap: str) -> bool:
        return can(self.role, cap)


async def _authenticate(authorization: str | None) -> Principal:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _SESSION
    try:
        claims = jwt.decode(token, _secret(), algorithms=["HS256"], options={"require": ["exp", "sub", "mid"]})
    except jwt.PyJWTError:
        raise _SESSION
    with repo.platform():  # we don't know the tenant yet; the membership tells us
        m = await repo.get("memberships", claims["mid"])
    user = await repo.get("users", claims["sub"])
    tenant = await repo.get("tenants", m["tenant_id"]) if m else None
    ok = m and user and tenant and m["user_id"] == user["_id"] and m["status"] == "active" and user["status"] == "active" and tenant["status"] == "active"
    if not ok:
        raise _SESSION
    return Principal(user["_id"], tenant["_id"], m["_id"], m["role"], user["email"], user["name"], tenant["name"])


async def get_principal(authorization: str | None = Header(None)):
    """Dependency for every protected route: authenticate, then run the request inside the user's tenant."""
    p = await _authenticate(authorization)
    with repo.tenant_context(p.tenant_id, actor=p.user_id, member=(p.membership_id, p.role)):
        yield p


def require_role(*roles: str):
    async def dep(p: Principal = Depends(get_principal)) -> Principal:
        if p.role not in roles:
            raise HTTPException(403, "Insufficient role")
        return p
    return dep


def require_cap(cap: str):
    async def dep(p: Principal = Depends(get_principal)) -> Principal:
        if not p.can(cap):
            raise HTTPException(403, "Insufficient role")
        return p
    return dep


# ---------- public routes: login / accept-invite ----------

router = APIRouter(prefix="/api/auth")


class LoginIn(BaseModel):
    email: str
    password: str
    tenant_id: str | None = None  # only picks among the user's OWN memberships; validated server-side


class AcceptIn(BaseModel):
    token: str
    password: str = ""


async def open_session(user: dict, tenant_id: str | None = None, via: str = "password", extra_audit: tuple | None = None) -> dict:
    """Pick the user's tenant (409 `choose_tenant` if several and none named), record the login, return the app session.
    Shared by password login and SSO so both obey exactly the same membership / suspension rules."""
    with repo.platform():
        ms = await repo.find("memberships", {"user_id": user["_id"], "status": "active"})
    options = []
    for m in ms:
        t = await repo.get("tenants", m["tenant_id"])
        if t and t["status"] == "active":
            options.append((m, t))
    if tenant_id:
        options = [o for o in options if o[1]["_id"] == tenant_id]
    if not options:
        raise _UNAUTH
    if len(options) > 1:
        raise HTTPException(409, {"code": "choose_tenant", "tenants": [{"id": t["_id"], "name": t["name"]} for _, t in options]})
    m, t = options[0]
    await repo.update("users", {"_id": user["_id"]}, {"last_login_at": now()})
    with repo.tenant_context(t["_id"], actor=user["_id"]):
        await repo.update("memberships", {"_id": m["_id"]}, {"last_login_at": now()})
        await audit("login", "user", user["_id"], {"via": via})
        if extra_audit:
            await audit(extra_audit[0], "user", user["_id"], extra_audit[1])
    return {
        "token": make_token(user["_id"], m["_id"]),
        "user": {"id": user["_id"], "email": user["email"], "name": user["name"]},
        "tenant": {"id": t["_id"], "name": t["name"]},
        "role": m["role"],
        "capabilities": sorted(CAPS[m["role"]]),
    }


@router.post("/login")
async def login(body: LoginIn):
    user = await repo.find_one("users", {"email": body.email.strip().lower()})
    try:
        _ph.verify(user["password_hash"] if user and user["password_hash"] else _DUMMY_HASH, body.password)
        good = bool(user and user["password_hash"] and user["status"] == "active")
    except VerifyMismatchError:
        good = False
    if not good:
        raise _UNAUTH
    return await open_session(user, body.tenant_id)


async def find_valid_invite(token: str) -> dict:
    """The pending, unexpired membership an invite token belongs to (400 otherwise)."""
    with repo.platform():
        m = await repo.find_one("memberships", {"invite_token_hash": hash_token(token), "status": "invited"})
    if not m or m["invite_expires_at"] < now():
        raise HTTPException(400, "Invite is invalid or expired")
    return m


async def activate_membership(m: dict, user_id: str) -> None:
    with repo.tenant_context(m["tenant_id"], actor=user_id):
        await repo.update("memberships", {"_id": m["_id"]}, {"status": "active", "invite_token_hash": None})


@router.post("/accept-invite")
async def accept_invite(body: AcceptIn):
    m = await find_valid_invite(body.token)
    user = await repo.get("users", m["user_id"])
    if not user["password_hash"]:  # first account: set the password. Existing users keep theirs (the token can't change it)
        if len(body.password) < MIN_PASSWORD:
            raise HTTPException(422, f"Password must be at least {MIN_PASSWORD} characters")
        await repo.update("users", {"_id": user["_id"]}, {"password_hash": hash_password(body.password)})
    await activate_membership(m, user["_id"])
    return {"ok": True}


@router.get("/me")
async def me(p: Principal = Depends(get_principal)):
    return {"user": {"id": p.user_id, "email": p.email, "name": p.name}, "tenant": {"id": p.tenant_id, "name": p.tenant_name}, "role": p.role, "capabilities": sorted(CAPS[p.role])}
