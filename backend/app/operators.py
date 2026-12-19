"""Platform operators: the people who onboard companies. A separate security domain from tenant users, on purpose:

- separate accounts (`operators`), never a role on a tenant membership, so no tenant bug, token or admin can become one;
- created/reset ONLY by the CLI (scripts/platform_admin.py); no HTTP route can create or promote an operator;
- password + mandatory authenticator code (TOTP, RFC 6238), replay-proof, secret encrypted at rest, single-use recovery codes;
- lockout after repeated failures; generic errors; every action in an append-only `platform_audit`;
- session = HttpOnly SameSite=Strict cookie holding a JWT with its OWN secret and audience, 30 minutes, operator re-checked per request;
- the whole surface answers 404 unless PLATFORM_ENABLED, and only from PLATFORM_ALLOWED_CIDRS;
- destructive actions need a fresh authenticator code (step-up);
- metadata only (app/ops.py): never candidates, messages or documents, and no "log in as".
"""
import base64
import hashlib
import hmac
import ipaddress
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import ops, repo
from .config import settings
from .db import new_global_id, now, ser
from .members import INVITE_DAYS
from .paging import PageParams, envelope

ENROL_HOURS = 24
MIN_PASSWORD = 14
MAX_FAILURES, LOCK_MINUTES = 5, 15
SESSION_MINUTES = 30
COOKIE, COOKIE_PATH = "tag_platform", "/api/platform"
AUDIENCE = "tag-platform"
CSRF_HEADER, CSRF_VALUE = "x-requested-with", "tag-platform"
_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("not-a-real-operator-password")
_UNAUTH = HTTPException(401, "Invalid credentials")
_NOT_FOUND = HTTPException(404, "Not Found")


# ---------- secrets / config ----------

# No development fallbacks, on purpose: a dev-mode backend can still point at a production database, and a fallback secret
# would be in the source code, letting anyone with the repo forge an operator session.
def _psecret() -> str:
    s = settings.platform_jwt_secret
    if len(s) < 32 or s == settings.jwt_secret:
        raise RuntimeError("PLATFORM_JWT_SECRET (32+ characters, different from JWT_SECRET) is required for the platform dashboard")
    return s


def _fernet() -> Fernet:
    if not settings.platform_totp_key:
        raise RuntimeError("PLATFORM_TOTP_KEY is required for the platform dashboard")
    return Fernet(settings.platform_totp_key.encode())


def _secret_of(op: dict) -> str | None:
    """The operator's decrypted authenticator secret; None if it can't be decrypted (e.g. PLATFORM_TOTP_KEY was changed)."""
    try:
        return _fernet().decrypt(op["totp_secret_enc"].encode()).decode() if op.get("totp_secret_enc") else None
    except InvalidToken:
        return None


def _networks() -> list:
    return [ipaddress.ip_network(c.strip(), strict=False) for c in settings.platform_allowed_cidrs.split(",") if c.strip()]


def check_config() -> None:
    """Called at startup: refuse to run an enabled, misconfigured dashboard rather than run it insecurely."""
    if not settings.platform_enabled:
        return
    _psecret()  # raises: missing, short, or the same as the tenant JWT_SECRET (in every environment)
    _fernet()  # raises on a missing/invalid key
    _networks()  # raises on a malformed PLATFORM_ALLOWED_CIDRS


def enrol_url(token: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/platform.html#enroll={token}"


# ---------- TOTP (RFC 6238, HMAC-SHA1, 30 s, 6 digits) ----------

_clock = time.time  # tests swap this to move time forward instead of sleeping 30 s


def totp(secret_b32: str, step: int) -> str:
    h = hmac.new(base64.b32decode(secret_b32), struct.pack(">Q", step), "sha1").digest()
    o = h[-1] & 0x0F
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def match_totp(secret_b32: str, code: str, last_step: int, at: float | None = None) -> int | None:
    """The time step `code` belongs to (+/-1 step for clock drift), or None. A step at or before `last_step` never matches,
    so a code that was already used (or an older one) cannot be replayed."""
    code = (code or "").strip().replace(" ", "")
    if len(code) != 6 or not code.isdigit():
        return None
    cur = int((_clock() if at is None else at) // 30)
    for step in (cur - 1, cur, cur + 1):
        if step > last_step and hmac.compare_digest(totp(secret_b32, step), code):
            return step
    return None


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _norm_recovery(code: str) -> str:
    return (code or "").strip().lower().replace("-", "").replace(" ", "")


# ---------- operator accounts (CLI only) ----------

async def _by_email(email: str) -> dict | None:
    return await repo.find_one("operators", {"email": email.strip().lower()})


def _enrolment_fields() -> tuple[str, dict]:
    token = secrets.token_urlsafe(32)
    return token, {
        "status": "pending", "password_hash": None, "totp_secret_enc": None, "pending_totp_enc": None, "last_totp_step": -1,
        "recovery_hashes": [], "failed_logins": 0, "locked_until": None, "session_epoch": _new_epoch(),
        "enroll_token_hash": _hash(token), "enroll_expires_at": now() + timedelta(hours=ENROL_HOURS),
    }


async def create_operator(email: str, name: str = "") -> str:
    email = email.strip().lower()
    if "@" not in email:
        raise ValueError("a valid email is required")
    if await _by_email(email):
        raise ValueError("an operator with that email already exists (use reset-operator)")
    token, fields = _enrolment_fields()
    await repo.insert("operators", {"_id": await new_global_id("op"), "email": email, "name": name.strip() or email,
                                    "created_at": now(), "last_login_at": None, **fields})
    return token


async def reset_operator(email: str) -> str:
    """Lost phone or password: wipe the credentials, end every session, issue a new enrolment link."""
    op = await _by_email(email)
    if not op:
        raise ValueError("no such operator")
    token, fields = _enrolment_fields()
    await repo.update("operators", {"_id": op["_id"]}, fields)
    return token


async def disable_operator(email: str) -> None:
    op = await _by_email(email)
    if not op:
        raise ValueError("no such operator")
    await repo.update("operators", {"_id": op["_id"]}, {"status": "disabled", "enroll_token_hash": None, "session_epoch": _new_epoch()})


async def list_operators() -> list[dict]:
    return await repo.find("operators", sort=("created_at", 1))


# ---------- audit (append-only: there is no route that edits or deletes it) ----------

def _client_ip(request: Request) -> str:
    if settings.platform_trust_proxy:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[-1].strip()  # the address OUR proxy saw (left-hand entries are client-controlled)
    return request.client.host if request.client else ""


async def paudit(request: Request, action: str, op: dict | None = None, target: str | None = None, meta: dict | None = None,
                 email: str | None = None) -> None:
    await repo.insert("platform_audit", {
        "_id": await new_global_id("pa"), "action": action, "operator_id": op["_id"] if op else None,
        "operator_email": op["email"] if op else (email or "")[:200], "target": target, "meta": meta or {},
        "ip": _client_ip(request), "user_agent": request.headers.get("user-agent", "")[:300], "at": now(),
    })


# ---------- gate + session ----------

async def gate(request: Request, response: Response) -> None:
    """Runs before every /api/platform route. Off -> 404. Outside the allowlist -> 404 (don't even confirm it exists)."""
    if not settings.platform_enabled:
        raise _NOT_FOUND
    nets = _networks()
    if nets:
        try:
            ip = ipaddress.ip_address(_client_ip(request))
        except ValueError:
            raise _NOT_FOUND
        if not any(ip in n for n in nets):
            raise _NOT_FOUND
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise HTTPException(403, "Missing request header")  # a cross-site form or image can't set a custom header
    response.headers["Cache-Control"] = "no-store"


def _new_epoch() -> str:
    """Revoking sessions = picking a new random epoch; a token is valid only while it carries the current one.
    (Not a timestamp: Mongo stores milliseconds, so a sign-out in the same millisecond as the sign-in wouldn't revoke it.)"""
    return secrets.token_hex(8)


def _session_token(op: dict) -> str:
    t = now()
    return jwt.encode({"sub": op["_id"], "aud": AUDIENCE, "typ": "platform", "ep": op["session_epoch"], "iat": t,
                       "exp": t + timedelta(minutes=SESSION_MINUTES)}, _psecret(), algorithm="HS256")


async def current_operator(request: Request) -> dict:
    try:
        c = jwt.decode(request.cookies.get(COOKIE, ""), _psecret(), algorithms=["HS256"], audience=AUDIENCE,
                       options={"require": ["exp", "sub", "aud", "ep"]})
    except jwt.PyJWTError:
        raise HTTPException(401, "Not signed in")
    op = await repo.get("operators", c["sub"])
    if not op or op["status"] != "active" or c.get("typ") != "platform" or not hmac.compare_digest(str(c["ep"]), str(op.get("session_epoch"))):
        raise HTTPException(401, "Not signed in")
    return op


async def step_up(request: Request, op: dict, code: str) -> None:
    """Destructive actions need a FRESH authenticator code, whatever the session says."""
    secret = _secret_of(op)
    step = match_totp(secret, code, op["last_totp_step"]) if secret else None
    # conditional write: two requests racing with the same code can't both succeed
    if step is None or not await repo.update("operators", {"_id": op["_id"], "last_totp_step": {"$lt": step}}, {"last_totp_step": step}):
        await paudit(request, "stepup.fail", op)
        raise HTTPException(403, "A new authenticator code is required (wait for the next one if you just used it)")


router = APIRouter(prefix="/api/platform", dependencies=[Depends(gate)], include_in_schema=False)


# ---------- enrolment (token from the CLI) ----------

class EnrolBeginIn(BaseModel):
    token: str


class EnrolCompleteIn(BaseModel):
    token: str
    password: str
    code: str


async def _enrolling(token: str) -> dict:
    op = await repo.find_one("operators", {"enroll_token_hash": _hash(token), "status": "pending"}) if token else None
    if not op or op["enroll_expires_at"] < now():
        raise HTTPException(400, "Enrolment link is invalid or expired")
    return op


@router.post("/enroll/begin")
async def enroll_begin(body: EnrolBeginIn):
    op = await _enrolling(body.token)
    secret = _secret_of({"totp_secret_enc": op.get("pending_totp_enc")})  # same key if the page is reopened
    if not secret:
        secret = base64.b32encode(secrets.token_bytes(20)).decode()
        await repo.update("operators", {"_id": op["_id"]}, {"pending_totp_enc": _fernet().encrypt(secret.encode()).decode()})
    label = quote(f"TAG Platform:{op['email']}")
    return {"email": op["email"], "secret": secret, "otpauth_uri": f"otpauth://totp/{label}?secret={secret}&issuer=TAG%20Platform&digits=6&period=30"}


@router.post("/enroll/complete")
async def enroll_complete(body: EnrolCompleteIn, request: Request):
    op = await _enrolling(body.token)
    if len(body.password) < MIN_PASSWORD:
        raise HTTPException(422, f"Password must be at least {MIN_PASSWORD} characters")
    if not op.get("pending_totp_enc"):
        raise HTTPException(400, "Start enrolment first")
    pending = _secret_of({"totp_secret_enc": op["pending_totp_enc"]})
    step = match_totp(pending, body.code, -1) if pending else None
    if step is None:
        raise HTTPException(422, "That code doesn't match. Check the authenticator app and the device clock.")
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(8)]
    await repo.update("operators", {"_id": op["_id"]}, {
        "status": "active", "password_hash": _ph.hash(body.password), "totp_secret_enc": op["pending_totp_enc"], "pending_totp_enc": None,
        "last_totp_step": step, "recovery_hashes": [_hash(_norm_recovery(c)) for c in codes], "failed_logins": 0, "locked_until": None,
        "enroll_token_hash": None, "enroll_expires_at": None, "session_epoch": _new_epoch(),
    })
    await paudit(request, "operator.enrol", op)
    return {"recovery_codes": codes}  # shown once


# ---------- login / logout / me ----------

class LoginIn(BaseModel):
    email: str
    password: str
    code: str | None = None
    recovery_code: str | None = None


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response):
    op = await _by_email(body.email)
    locked = bool(op and op.get("locked_until") and op["locked_until"] > now())
    try:
        _ph.verify(op["password_hash"] if op and op.get("password_hash") else _DUMMY_HASH, body.password)
        pw_ok = bool(op and op.get("password_hash"))
    except VerifyMismatchError:
        pw_ok = False
    second: dict | None = None
    if pw_ok and not locked and op["status"] == "active":
        if body.code:
            secret = _secret_of(op)
            step = match_totp(secret, body.code, op["last_totp_step"]) if secret else None
            # conditional writes consume the factor: two requests racing with the same code can't both get in
            if step is not None and await repo.update("operators", {"_id": op["_id"], "last_totp_step": {"$lt": step}}, {"last_totp_step": step}):
                second = {}
        elif body.recovery_code:
            h = _hash(_norm_recovery(body.recovery_code))
            left = [x for x in op["recovery_hashes"] if x != h]
            if h in op["recovery_hashes"] and await repo.update("operators", {"_id": op["_id"], "recovery_hashes": h}, {"recovery_hashes": left}):
                second = {"recovery_hashes": left}  # single use
    if second is None:  # every failure looks the same from outside
        if op:
            fails = 0 if locked else op.get("failed_logins", 0) + 1
            fields = {"failed_logins": fails}
            if fails >= MAX_FAILURES:
                fields = {"failed_logins": 0, "locked_until": now() + timedelta(minutes=LOCK_MINUTES)}
            if not locked:
                await repo.update("operators", {"_id": op["_id"]}, fields)
        await paudit(request, "login.locked" if locked else "login.fail", op, email=body.email)
        raise _UNAUTH
    await repo.update("operators", {"_id": op["_id"]}, {"failed_logins": 0, "locked_until": None, "last_login_at": now()})
    await paudit(request, "login.ok", op, meta={"factor": "totp" if body.code else "recovery_code"})
    response.set_cookie(COOKIE, _session_token(op), max_age=SESSION_MINUTES * 60, httponly=True, samesite="strict",
                        secure=settings.environment != "development", path=COOKIE_PATH)
    return {"email": op["email"], "name": op["name"], "recovery_codes_left": len(second.get("recovery_hashes", op["recovery_hashes"]))}


@router.post("/logout")
async def logout(request: Request, response: Response):
    try:
        op = await current_operator(request)
        await repo.update("operators", {"_id": op["_id"]}, {"session_epoch": _new_epoch()})  # a copied cookie dies too
        await paudit(request, "logout", op)
    except HTTPException:
        pass  # already signed out
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    return {"ok": True}


@router.get("/me")
async def me(op: dict = Depends(current_operator)):
    return {"email": op["email"], "name": op["name"], "recovery_codes_left": len(op["recovery_hashes"])}


# ---------- companies (metadata only) ----------

def _invite_url(token: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/accept-invite?token={token}"


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def _tenant_row(t: dict) -> dict:
    return {"id": t["_id"], "name": t["name"], "status": t["status"], "created_at": _iso(t.get("created_at")),
            "members": t["members"], "members_by_status": t["members_by_status"], "candidates": t["candidates"]}


class CompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    admin_email: str = Field(min_length=3, max_length=254)
    admin_name: str = Field("", max_length=120)


class StepUpIn(BaseModel):
    code: str


@router.get("/tenants")
async def tenants(p: PageParams = Depends(), op: dict = Depends(current_operator)):
    rows, total = await ops.listing(p.limit, p.skip)
    return envelope([_tenant_row(t) for t in rows], total, p)


@router.post("/tenants", status_code=201)
async def create_tenant(body: CompanyIn, request: Request, op: dict = Depends(current_operator)):
    try:
        t, token = await ops.create_company(body.name, body.admin_email, body.admin_name)
    except ValueError as e:
        raise HTTPException(422, str(e))
    await paudit(request, "tenant.create", op, t["_id"], {"name": t["name"], "admin_email": body.admin_email.strip().lower()})
    return {"tenant": {"id": t["_id"], "name": t["name"], "status": t["status"]}, "invite_url": _invite_url(token), "invite_days": INVITE_DAYS}


@router.get("/tenants/{tenant_id}")
async def tenant(tenant_id: str, op: dict = Depends(current_operator)):
    t = await ops.tenant_detail(tenant_id)
    if not t:
        raise _NOT_FOUND
    members = [{**m, "last_login_at": _iso(m["last_login_at"]), "invite_expires_at": _iso(m["invite_expires_at"])} for m in t["members_list"]]
    return {**_tenant_row(t), "members_list": members}


@router.post("/tenants/{tenant_id}/members/{mid}/reissue-invite")
async def reissue(tenant_id: str, mid: str, request: Request, op: dict = Depends(current_operator)):
    try:
        token = await ops.reissue_invite_for(tenant_id, mid)
    except ValueError as e:
        raise HTTPException(409, str(e))
    await paudit(request, "invite.reissue", op, tenant_id, {"membership_id": mid})
    return {"invite_url": _invite_url(token), "invite_days": INVITE_DAYS}


async def _set_status(tenant_id: str, status: str, body: StepUpIn, request: Request, op: dict) -> dict:
    if not await repo.get("tenants", tenant_id):
        raise _NOT_FOUND
    await step_up(request, op, body.code)
    await ops.set_status(tenant_id, status)
    await paudit(request, f"tenant.{'suspend' if status == 'suspended' else 'resume'}", op, tenant_id)
    return {"id": tenant_id, "status": status}


@router.post("/tenants/{tenant_id}/suspend")
async def suspend(tenant_id: str, body: StepUpIn, request: Request, op: dict = Depends(current_operator)):
    return await _set_status(tenant_id, "suspended", body, request, op)


@router.post("/tenants/{tenant_id}/resume")
async def resume(tenant_id: str, body: StepUpIn, request: Request, op: dict = Depends(current_operator)):
    return await _set_status(tenant_id, "active", body, request, op)


@router.get("/audit")
async def audit_log(p: PageParams = Depends(), op: dict = Depends(current_operator)):
    rows = await repo.find("platform_audit", sort=("at", -1), limit=p.limit, skip=p.skip)
    return envelope([ser(r) for r in rows], await repo.count("platform_audit"), p)
