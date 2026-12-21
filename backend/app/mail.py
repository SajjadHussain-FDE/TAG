"""Recruiter mailboxes: connect (OAuth), send, fetch. Gmail and Microsoft 365 share one tiny interface so tests can swap in a fake.

Authorisation: a mailbox belongs to the member who connected it and is only ever read or sent from on that member's behalf, inside their
tenant. Only the owner changes its switches (monitor / send / auto-send); an admin may see that it exists and disconnect it, never read it.
Only mail that arrives AFTER connecting is fetched. The refresh token is stored encrypted (MAILBOX_TOKEN_KEY); each call trades it for a short
access token (shortcut: one extra HTTP round trip per call; cache access tokens if polling volume ever matters).

The browser flow: the SPA asks for the provider URL (authenticated POST), the provider redirects to <PUBLIC_BASE_URL>/mailbox-callback, and the SPA
POSTs code+state back WITH the user's session. So the callback is bound to the logged-in member and cannot be completed by someone else's browser."""
import base64
import hashlib
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from urllib.parse import urlencode

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import repo, tenancy
from .actions import event
from .auth import Principal, _secret, get_principal
from .config import settings
from .db import new_id, now, ser
from .files import MAX_BYTES, TYPES
from .sso import _creds

log = logging.getLogger("tag.mail")
router = APIRouter(prefix="/api/mailboxes", dependencies=[Depends(get_principal)])


class AuthError(Exception):
    """The provider no longer accepts our token (user revoked access, password changed...)."""


EMAIL_RE = re.compile(r"^[\w.+\-]+@[\w\-]+(\.[\w\-]+)+$")  # strict on purpose: no quotes/spaces/operators can reach a provider query


def clean(addresses) -> list[str]:
    """The only senders we ever ask a provider for: lowercase, de-duplicated, and safe to put inside a query."""
    return sorted({a.strip().lower() for a in addresses if a and EMAIL_RE.match(a.strip())})


def chunks(items: list, n: int):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def gmail_query(since: float, senders: list[str]) -> str:
    return f"in:inbox after:{int(since)} from:({' OR '.join(senders)})"


def graph_filter(iso: str, senders: list[str]) -> str:
    return f"receivedDateTime ge {iso} and ({' or '.join(f'from/emailAddress/address eq {chr(39)}{s}{chr(39)}' for s in senders)})"


def _ext_ok(name: str, size: int) -> bool:
    return name.rsplit(".", 1)[-1].lower() in TYPES and 0 < size <= MAX_BYTES


def explain(r: httpx.Response) -> str:
    """One short line from a provider's error body (OAuth: error + error_description; Graph/Gmail: error.code + error.message). Never contains our secrets."""
    try:
        b = r.json()
    except ValueError:
        b = None
    b = b if isinstance(b, dict) else {}
    e = b.get("error")
    text = f"{e.get('code') or e.get('status') or ''}: {e.get('message', '')}" if isinstance(e, dict) else f"{e or ''}: {b.get('error_description', '')}"
    text = text.strip(" :")
    return (text.splitlines()[0] if text else f"HTTP {r.status_code}")[:300]


def _check(r: httpx.Response, url: str) -> None:
    """401/403 (and a rejected token request) mean the provider no longer trusts our access: AuthError. Anything else is a plain failure with the provider's reason."""
    if r.is_success:
        return
    if r.status_code in (401, 403) or (r.status_code == 400 and "token" in url):
        raise AuthError(explain(r))
    raise RuntimeError(explain(r))


async def _post(url: str, **kw) -> dict:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(url, **kw)
    _check(r, url)
    return r.json() if r.content else {}


async def _get(url: str, token: str, **params) -> dict:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(url, headers={"Authorization": f"Bearer {token}", "Prefer": 'outlook.body-content-type="text"'}, params=params)
    _check(r, url)
    return r.json()


def _mime(frm: str, to: str, subject: str, body: str, files: list[tuple[str, bytes]]) -> EmailMessage:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = frm, to, subject
    m.set_content(body)
    for name, data in files:
        kind = ("text", "calendar") if name.endswith(".ics") else ("application", "octet-stream")
        m.add_attachment(data, maintype=kind[0], subtype=kind[1], filename=name)
    return m


class Google:
    name = "google"
    scope = "openid email https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send"
    auth, token = "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"
    extra = {"access_type": "offline", "prompt": "consent"}  # consent forces a refresh token even on a repeat connect

    async def exchange(self, code: str, verifier: str, redirect: str) -> tuple[str, str]:
        cid, secret = _creds("google")
        t = await _post(self.token, data={"code": code, "client_id": cid, "client_secret": secret, "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier})
        me = await _get("https://openidconnect.googleapis.com/v1/userinfo", t["access_token"])
        return t.get("refresh_token", ""), me["email"].lower()

    async def _access(self, refresh: str) -> str:
        cid, secret = _creds("google")
        return (await _post(self.token, data={"refresh_token": refresh, "client_id": cid, "client_secret": secret, "grant_type": "refresh_token"}))["access_token"]

    async def list_new(self, refresh: str, since: float, senders: list[str]) -> list[dict]:
        """Only mail FROM `senders` is requested, and each hit's sender is re-checked on its headers before the body or attachments are read."""
        tok, base, out, allowed = await self._access(refresh), "https://gmail.googleapis.com/gmail/v1/users/me", [], set(senders)
        for part in chunks(senders, 30):
            for i in (await _get(f"{base}/messages", tok, q=gmail_query(since, part), maxResults=50)).get("messages", []):
                head = await _get(f"{base}/messages/{i['id']}", tok, format="metadata", metadataHeaders="From")
                frm = next((x["value"] for x in head["payload"].get("headers", []) if x["name"].lower() == "from"), "")
                if parseaddr(frm)[1].lower() not in allowed:
                    continue
                m = await _get(f"{base}/messages/{i['id']}", tok, format="full")
                h = {x["name"].lower(): x["value"] for x in m["payload"].get("headers", [])}
                text, atts, todo = "", [], [m["payload"]]
                while todo:
                    p = todo.pop()
                    todo += p.get("parts", [])
                    b = p.get("body", {})
                    if p.get("mimeType") == "text/plain" and b.get("data") and not p.get("filename"):
                        text += base64.urlsafe_b64decode(b["data"] + "==").decode("utf-8", "replace")
                    elif p.get("filename") and b.get("attachmentId") and _ext_ok(p["filename"], b.get("size", 0)):
                        att = await _get(f"{base}/messages/{m['id']}/attachments/{b['attachmentId']}", tok)
                        atts.append({"name": p["filename"], "data": base64.urlsafe_b64decode(att["data"] + "==")})
                out.append({"id": m["id"], "thread_id": m["threadId"], "from": h.get("from", ""), "subject": h.get("subject", ""), "body": text,
                            "at": int(m["internalDate"]) / 1000, "attachments": atts})
        return out

    async def send(self, refresh: str, frm: str, to: str, subject: str, body: str, thread_id: str | None, files: list) -> dict:
        raw = base64.urlsafe_b64encode(_mime(frm, to, subject, body, files).as_bytes()).decode()
        r = await _post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", headers={"Authorization": f"Bearer {await self._access(refresh)}"},
                        json={"raw": raw, **({"threadId": thread_id} if thread_id else {})})
        return {"id": r["id"], "thread_id": r["threadId"]}


class Microsoft:
    name = "microsoft"
    scope = "openid email offline_access https://graph.microsoft.com/Mail.Read https://graph.microsoft.com/Mail.Send https://graph.microsoft.com/User.Read"
    auth = "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize"
    token = "https://login.microsoftonline.com/organizations/oauth2/v2.0/token"
    extra = {"prompt": "consent"}
    g = "https://graph.microsoft.com/v1.0"

    async def exchange(self, code: str, verifier: str, redirect: str) -> tuple[str, str]:
        cid, secret = _creds("microsoft")
        t = await _post(self.token, data={"code": code, "client_id": cid, "client_secret": secret, "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier, "scope": self.scope})
        me = await _get(f"{self.g}/me", t["access_token"])
        return t.get("refresh_token", ""), (me.get("mail") or me["userPrincipalName"]).lower()

    async def _access(self, refresh: str) -> str:
        cid, secret = _creds("microsoft")
        return (await _post(self.token, data={"refresh_token": refresh, "client_id": cid, "client_secret": secret, "grant_type": "refresh_token", "scope": self.scope}))["access_token"]

    async def list_new(self, refresh: str, since: float, senders: list[str]) -> list[dict]:
        """Same two steps as Google: a sender-filtered metadata listing (no bodies), then body + attachments only for senders on the list."""
        tok, out, allowed = await self._access(refresh), [], set(senders)
        iso = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for part in chunks(senders, 15):
            rows = (await _get(f"{self.g}/me/mailFolders/inbox/messages", tok, **{"$filter": graph_filter(iso, part), "$orderby": "receivedDateTime desc", "$top": 50,
                                                                                 "$select": "id,from,conversationId,receivedDateTime"})).get("value", [])
            for r in rows:
                if r.get("from", {}).get("emailAddress", {}).get("address", "").lower() not in allowed:
                    continue
                m = await _get(f"{self.g}/me/messages/{r['id']}", tok, **{"$expand": "attachments"})
                out.append({"id": m["id"], "thread_id": m.get("conversationId"), "from": m.get("from", {}).get("emailAddress", {}).get("address", ""), "subject": m.get("subject", ""),
                            "body": m.get("body", {}).get("content", ""), "at": datetime.fromisoformat(m["receivedDateTime"].replace("Z", "+00:00")).timestamp(),
                            "attachments": [{"name": a["name"], "data": base64.b64decode(a["contentBytes"])} for a in m.get("attachments", [])
                                            if a.get("contentBytes") and _ext_ok(a["name"], a.get("size", 0))]})
        return out

    async def send(self, refresh: str, frm: str, to: str, subject: str, body: str, thread_id: str | None, files: list) -> dict:
        h = {"Authorization": f"Bearer {await self._access(refresh)}"}
        d = await _post(f"{self.g}/me/messages", headers=h, json={"subject": subject, "body": {"contentType": "Text", "content": body}, "toRecipients": [{"emailAddress": {"address": to}}],
                                                                  "attachments": [{"@odata.type": "#microsoft.graph.fileAttachment", "name": n, "contentBytes": base64.b64encode(b).decode()} for n, b in files]})
        await _post(f"{self.g}/me/messages/{d['id']}/send", headers=h)
        return {"id": d["id"], "thread_id": d.get("conversationId")}


PROVIDERS = {"google": Google(), "microsoft": Microsoft()}  # tests register a fake here


def _fernet() -> Fernet:
    if not settings.mailbox_token_key:
        raise HTTPException(503, "MAILBOX_TOKEN_KEY is not set (backend/.env)")
    return Fernet(settings.mailbox_token_key.encode())


def token_of(mb: dict) -> str:
    try:
        return _fernet().decrypt(mb["token_enc"].encode()).decode()
    except InvalidToken:
        raise AuthError("stored token unreadable")


async def mailbox_for(member_id: str | None) -> dict | None:
    """The member's mailbox that may send (connected, sending switched on)."""
    return await repo.find_one("mailboxes", {"owner_member_id": member_id, "status": "connected", "send_enabled": True}) if member_id else None


async def send(mb: dict, to: str, subject: str, body: str, thread_id: str | None = None, files: list | None = None) -> dict:
    """Send as the mailbox owner. A token the provider rejects marks the mailbox as needing reconnection."""
    try:
        return await PROVIDERS[mb["provider"]].send(token_of(mb), mb["address"], to, subject, body, thread_id, files or [])
    except AuthError:
        await repo.update("mailboxes", {"_id": mb["_id"]}, {"status": "error"})
        raise RuntimeError("Mailbox access was revoked: reconnect it")


# ---------- routes ----------

def _public(m: dict) -> dict:
    return {k: v for k, v in ser(m).items() if k not in ("token_enc", "lock_until", "cursor")}


async def _mine(mid: str, p: Principal) -> dict:
    m = await repo.find_one("mailboxes", {"_id": mid, "owner_member_id": p.membership_id})
    if not m:
        raise HTTPException(404, "Mailbox not found")
    return m


@router.get("/providers")
async def providers():
    """Which connect buttons can work (booleans only). Declared before /{mid} routes so it isn't taken for a mailbox id."""
    return {**{n: all(_creds(n)) for n in PROVIDERS if n in ("google", "microsoft")}, "key_set": bool(settings.mailbox_token_key)}


@router.get("")
async def list_mailboxes(p: Principal = Depends(get_principal)):
    """Yours; an admin sees every mailbox's metadata (never its mail)."""
    f = {} if p.can("org.manage") else {"owner_member_id": p.membership_id}
    watching = await repo.count("candidates", {"owner_member_id": p.membership_id})
    return [{**_public(m), "mine": m["owner_member_id"] == p.membership_id, **({"watching": watching} if m["owner_member_id"] == p.membership_id else {})} for m in await repo.find("mailboxes", f)]


@router.post("/connect/{provider}")
async def connect(provider: str, p: Principal = Depends(get_principal)):
    if provider not in PROVIDERS or not all(_creds(provider)):
        raise HTTPException(404, "Unknown or unconfigured provider")
    _fernet()
    verifier = secrets.token_urlsafe(48)
    state = jwt.encode({"p": provider, "mid": p.membership_id, "v": verifier, "purpose": "mailbox", "exp": now() + timedelta(minutes=10)}, _secret(), algorithm="HS256")
    pr = PROVIDERS[provider]
    q = {"client_id": _creds(provider)[0], "redirect_uri": _redirect(), "response_type": "code", "scope": pr.scope, "state": state, **pr.extra,
         "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode(), "code_challenge_method": "S256"}
    return {"url": f"{pr.auth}?{urlencode(q)}"}


def _redirect() -> str:
    return f"{settings.public_base_url.rstrip('/')}/mailbox-callback"


class CallbackIn(BaseModel):
    code: str
    state: str


@router.post("/callback", status_code=201)
async def callback(body: CallbackIn, p: Principal = Depends(get_principal)):
    try:
        st = jwt.decode(body.state, _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(400, "Connection expired: start again")
    if st.get("purpose") != "mailbox" or st["mid"] != p.membership_id:  # a state minted for someone else can't be completed by you
        raise HTTPException(400, "Connection expired: start again")
    enc = _fernet()
    try:
        refresh, address = await PROVIDERS[st["p"]].exchange(body.code, st["v"], _redirect())
    except (AuthError, RuntimeError) as e:  # the provider's own reason (e.g. "invalid_client: AADSTS7000215 ...") so the cause can be fixed
        raise HTTPException(400, f"The provider refused the connection ({e})")
    except Exception as e:
        log.exception("mailbox connect failed")
        raise HTTPException(400, f"Could not complete the connection ({type(e).__name__}); see the server log")
    if not refresh:
        raise HTTPException(400, "The provider gave no long-lived access: remove TAG from your account's connected apps and retry")
    fields = {"provider": st["p"], "address": address, "token_enc": enc.encrypt(refresh.encode()).decode(), "status": "connected", "cursor": time.time(), "connected_at": now()}
    old = await repo.find_one("mailboxes", {"owner_member_id": p.membership_id, "address": address})
    if old:  # reconnect: keep the owner's switches
        await repo.update("mailboxes", {"_id": old["_id"]}, fields)
        mid = old["_id"]
    else:
        mid = await new_id("mbx")
        await repo.insert("mailboxes", {"_id": mid, "owner_member_id": p.membership_id, **fields, "monitor_enabled": True, "send_enabled": True,
                                        "auto_send_allowed": False, "lock_until": None, "last_sync_at": None})
    await event("mailbox_connected", "user", detail={"mailbox_id": mid, "address": address, "provider": st["p"]})
    return _public(await repo.get("mailboxes", mid))


class FlagsIn(BaseModel):
    monitor_enabled: bool | None = None
    send_enabled: bool | None = None
    auto_send_allowed: bool | None = None


@router.patch("/{mid}")
async def set_flags(mid: str, body: FlagsIn, p: Principal = Depends(get_principal)):
    m = await _mine(mid, p)
    f = body.model_dump(exclude_none=True)
    if f:
        await repo.update("mailboxes", {"_id": m["_id"]}, f)
        await event("mailbox_flags", "user", detail={"mailbox_id": mid, **f})
    return _public(await repo.get("mailboxes", mid))


@router.delete("/{mid}")
async def disconnect(mid: str, p: Principal = Depends(get_principal)):
    m = await repo.get("mailboxes", mid)
    if not m or not (m["owner_member_id"] == p.membership_id or p.can("org.manage")):
        raise HTTPException(404, "Mailbox not found")
    await repo.update("mailboxes", {"_id": mid}, {"status": "revoked", "token_enc": "", "monitor_enabled": False, "send_enabled": False, "auto_send_allowed": False})
    await event("mailbox_disconnected", "user", detail={"mailbox_id": mid})
    return {"ok": True}


@router.post("/{mid}/sync")
async def sync_now(mid: str, p: Principal = Depends(get_principal)):
    from .inbound import sync_mailbox
    return {"stored": await sync_mailbox(await _mine(mid, p))}
