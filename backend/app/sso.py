"""Sign in with Google / Microsoft (OpenID Connect, authorization-code flow + PKCE + state + nonce).

Invited users only: SSO never creates a user or a company. It only proves *who someone is*; the same membership, role,
deactivation and suspension rules as password login then decide whether they get in (auth.open_session).

How an identity maps to a user is the security-critical part (see resolve_user):
  1. an already-linked identity (provider + subject [+ Microsoft tenant]) always wins, whatever email the provider shows now;
  2. an invite token links the identity only if the provider ALSO vouches for the invited email (the token alone is not proof:
     the inviting admin holds it, and users are global);
  3. otherwise only a PROVIDER-VERIFIED email may link to an existing active user. Google says so with `email_verified`.
     Microsoft's plain `email` claim can be set by any directory admin (the "nOAuth" attack), so it is trusted only when the
     optional claim `xms_edov` (email domain owner verified) is true.
"""
import asyncio
import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from . import repo
from .auth import _SESSION, _secret, activate_membership, find_valid_invite, open_session
from .config import settings
from .db import now

router = APIRouter(prefix="/api/auth")

COOKIE = "tag_sso"
COOKIE_PATH = "/api/auth/sso"
MS_PERSONAL_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"  # personal Microsoft accounts: unsupported by choice

PROVIDERS = {
    "google": {
        "auth": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "jwks": "https://www.googleapis.com/oauth2/v3/certs",
        "extra": {"prompt": "select_account"},
    },
    "microsoft": {  # work/school accounts from any company ("organizations")
        "auth": "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
        "jwks": "https://login.microsoftonline.com/organizations/discovery/v2.0/keys",
        "extra": {"prompt": "select_account", "response_mode": "query"},
    },
}


class SsoError(Exception):
    """Carries a short machine code that the login page turns into a friendly sentence. Never provider details."""


def _creds(provider: str) -> tuple[str, str]:
    return getattr(settings, f"{provider}_client_id"), getattr(settings, f"{provider}_client_secret")


def _configured(provider: str) -> bool:
    if settings.environment != "development" and "localhost" in settings.public_base_url:
        return False  # fail closed: redirect URIs would point users at localhost
    return provider in PROVIDERS and all(_creds(provider))


def _redirect_uri(provider: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/api/auth/sso/{provider}/callback"


def _app(path: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}{path}"  # only ever fixed paths: no open redirect


@router.get("/providers")
async def providers():
    return {p: _configured(p) for p in PROVIDERS}


# ---------- step 1: send the browser to the provider ----------

@router.get("/sso/{provider}/start")
async def start(provider: str, invite: str | None = None):
    if not _configured(provider):
        raise HTTPException(404, "Unknown or unconfigured provider")
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {
        "client_id": _creds(provider)[0], "redirect_uri": _redirect_uri(provider), "response_type": "code",
        "scope": "openid email profile", "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256", **PROVIDERS[provider]["extra"],
    }
    # The cookie ties the flow to THIS browser (state check) and carries the PKCE verifier; it is signed so it cannot be edited.
    cookie = jwt.encode(
        {"p": provider, "s": state, "n": nonce, "v": verifier, "inv": invite, "purpose": "sso_state", "exp": now() + timedelta(minutes=10)},
        _secret(), algorithm="HS256",
    )
    r = RedirectResponse(f"{PROVIDERS[provider]['auth']}?{urlencode(params)}", status_code=302)
    r.set_cookie(COOKIE, cookie, max_age=600, httponly=True, samesite="lax", secure=settings.environment != "development", path=COOKIE_PATH)
    return r


# ---------- step 2: the provider sends the browser back ----------

@dataclass(frozen=True)
class Identity:
    provider: str
    sub: str
    tid: str | None  # Microsoft directory id; None for Google
    email: str | None
    email_trusted: bool
    name: str


def _signing_key(provider: str, id_token: str):
    """The provider's public key for this token (cached by PyJWKClient). Blocking HTTP, so callers run it in a thread."""
    return jwt.PyJWKClient(PROVIDERS[provider]["jwks"], cache_keys=True).get_signing_key_from_jwt(id_token).key


async def _exchange(provider: str, code: str, verifier: str) -> str:
    cid, secret = _creds(provider)
    async with httpx.AsyncClient(timeout=10) as http:
        r = await http.post(PROVIDERS[provider]["token"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": _redirect_uri(provider),
            "client_id": cid, "client_secret": secret, "code_verifier": verifier,
        })
    if r.status_code != 200 or "id_token" not in r.json():
        raise SsoError("provider_error")
    return r.json()["id_token"]


async def verify_id_token(provider: str, id_token: str, nonce: str) -> Identity:
    try:
        key = await asyncio.to_thread(_signing_key, provider, id_token)
        c = jwt.decode(id_token, key, algorithms=["RS256"], audience=_creds(provider)[0], leeway=60,
                       options={"require": ["exp", "iat", "iss", "sub", "aud"]})
    except jwt.PyJWTError:
        raise SsoError("bad_token")
    if not hmac.compare_digest(str(c.get("nonce", "")), nonce):
        raise SsoError("bad_token")
    if provider == "google":
        if c["iss"] not in ("https://accounts.google.com", "accounts.google.com"):
            raise SsoError("bad_token")
        trusted = c.get("email_verified") is True
        tid = None
    else:
        tid = c.get("tid")
        if not tid or tid == MS_PERSONAL_TENANT or c["iss"] != f"https://login.microsoftonline.com/{tid}/v2.0":
            raise SsoError("bad_token")  # the issuer must be the token's OWN directory
        trusted = str(c.get("xms_edov", "")).lower() in ("true", "1")
    email = (c.get("email") or "").strip().lower() or None
    return Identity(provider, str(c["sub"]), tid, email, bool(trusted and email), c.get("name") or email or "")


def _identity_match(i: Identity) -> dict:
    return {"identities": {"$elemMatch": {"provider": i.provider, "sub": i.sub, "tid": i.tid}}}


async def _link(user: dict, i: Identity) -> None:
    entry = {"provider": i.provider, "sub": i.sub, "tid": i.tid, "email": i.email, "linked_at": now()}
    await repo.update("users", {"_id": user["_id"]}, {"identities": [*user.get("identities", []), entry]})  # unique index = backstop


async def resolve_user(i: Identity, invite_token: str | None) -> tuple[dict, bool]:
    """Returns (user, newly_linked). Never creates a user. Raises SsoError."""
    linked = await repo.find_one("users", _identity_match(i))
    if invite_token:
        try:
            m = await find_valid_invite(invite_token)
        except HTTPException:
            raise SsoError("invite_invalid")
        user = await repo.get("users", m["user_id"])
        # The token alone proves nothing about the person: the inviting admin is handed it, and users are global (an admin could invite
        # an existing member of ANOTHER company). So the provider must also vouch for the invited address.
        if not i.email_trusted:
            raise SsoError("email_unverified")
        if i.email != user["email"]:
            raise SsoError("email_mismatch")  # the invite was for a different address than this Google/Microsoft account
        if linked and linked["_id"] != user["_id"]:
            raise SsoError("identity_in_use")
        if not linked:
            await _link(user, i)
        await activate_membership(m, user["_id"])
        return user, not linked
    if linked:
        return linked, False
    if not i.email_trusted:
        raise SsoError("no_account")  # same code as "unknown email" so nobody can probe which emails exist
    user = await repo.find_one("users", {"email": i.email})
    if not user or user["status"] != "active":
        raise SsoError("no_account")
    await _link(user, i)
    return user, True


def _fail(code: str) -> RedirectResponse:
    r = RedirectResponse(_app(f"/login?{urlencode({'sso_error': code})}"), status_code=303)
    r.delete_cookie(COOKIE, path=COOKIE_PATH)
    return r


@router.get("/sso/{provider}/callback")
async def callback(provider: str, request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    if not _configured(provider):
        raise HTTPException(404, "Unknown or unconfigured provider")
    try:
        try:
            flow = jwt.decode(request.cookies.get(COOKIE, ""), _secret(), algorithms=["HS256"], options={"require": ["exp"]})
        except jwt.PyJWTError:
            raise SsoError("expired")
        if flow.get("purpose") != "sso_state" or flow["p"] != provider or not state or not hmac.compare_digest(flow["s"], state):
            raise SsoError("bad_state")
        if error or not code:
            raise SsoError("denied")
        ident = await verify_id_token(provider, await _exchange(provider, code, flow["v"]), flow["n"])
        with repo.platform():
            user, new_link = await resolve_user(ident, flow.get("inv"))
        if user["status"] != "active":
            raise SsoError("no_account")
    except SsoError as e:
        return _fail(str(e))
    handoff = jwt.encode(
        {"sub": user["_id"], "purpose": "sso", "via": provider, "new": new_link, "iat": now(), "exp": now() + timedelta(minutes=5)},
        _secret(), algorithm="HS256",
    )
    r = RedirectResponse(_app(f"/sso-complete#t={handoff}"), status_code=303)  # fragment: never sent to any server or log
    r.delete_cookie(COOKIE, path=COOKIE_PATH)
    return r


# ---------- step 3: the frontend trades the short hand-off token for a normal session ----------

class SessionIn(BaseModel):
    t: str
    tenant_id: str | None = None


@router.post("/sso/session")
async def session(body: SessionIn):
    try:
        c = jwt.decode(body.t, _secret(), algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        raise _SESSION
    if c.get("purpose") != "sso":  # a normal session token (or anything else we signed) is not accepted here
        raise _SESSION
    user = await repo.get("users", c["sub"])
    if not user or user["status"] != "active":
        raise _SESSION
    return await open_session(user, body.tenant_id, via=f"sso:{c['via']}", extra_audit=("sso_link", {"provider": c["via"]}) if c.get("new") else None)
