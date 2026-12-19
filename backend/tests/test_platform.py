"""Platform operator dashboard: a separate security domain. Proves it is off by default, IP-gated, MFA-only, replay- and
lockout-protected, never interchangeable with tenant tokens, metadata-only, and audited."""
import base64
import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet

from app import operators, repo
from app.auth import make_token
from app.config import settings
from app.db import get_db, now
from app.members import invite_member
from app.main import app
from tests.helpers import PW, add_user, login, make_tenant

H = {"x-requested-with": "tag-platform"}


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t

    def tick(self):
        self.t += 30


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(operators, "_clock", c)
    return c


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(settings, "platform_enabled", True)
    monkeypatch.setattr(settings, "platform_allowed_cidrs", "")
    monkeypatch.setattr(settings, "platform_trust_proxy", False)
    monkeypatch.setattr(settings, "platform_jwt_secret", "p" * 48)
    monkeypatch.setattr(settings, "platform_totp_key", Fernet.generate_key().decode())


@pytest.fixture
async def pc(on):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=H) as c:
        yield c


def code(secret: str, clock: Clock) -> str:
    return operators.totp(secret, int(clock() // 30))


async def enrol(pc, clock, email="op@tag.io") -> tuple[str, list[str]]:
    tok = await operators.create_operator(email, "Op")
    secret = (await pc.post("/api/platform/enroll/begin", json={"token": tok})).json()["secret"]
    r = await pc.post("/api/platform/enroll/complete", json={"token": tok, "password": "a-long-operator-pw", "code": code(secret, clock)})
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


async def signin(pc, clock, email="op@tag.io") -> str:
    secret, _ = await enrol(pc, clock, email)
    clock.tick()  # the enrolment code is spent; a login needs the next one
    r = await pc.post("/api/platform/login", json={"email": email, "password": "a-long-operator-pw", "code": code(secret, clock)})
    assert r.status_code == 200, r.text
    return secret


def test_totp_matches_rfc6238_vectors():
    s = base64.b32encode(b"12345678901234567890").decode()
    for t, want in [(59, "287082"), (1111111109, "081804"), (1111111111, "050471"), (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")]:
        assert operators.totp(s, t // 30) == want
        assert operators.match_totp(s, want, -1, at=t) == t // 30
        assert operators.match_totp(s, want, t // 30, at=t) is None  # already used -> replay refused


async def test_off_by_default_even_with_a_valid_session(pc, clock, monkeypatch):
    await signin(pc, clock)
    assert (await pc.get("/api/platform/me")).status_code == 200
    monkeypatch.setattr(settings, "platform_enabled", False)
    for method, path in [("GET", "/api/platform/me"), ("GET", "/api/platform/tenants"), ("POST", "/api/platform/login"), ("POST", "/api/platform/enroll/begin")]:
        assert (await pc.request(method, path, json={})).status_code == 404
    assert not any(p.startswith("/api/platform") for p in app.openapi()["paths"])  # not advertised either


async def test_ip_allowlist(pc, clock, monkeypatch):
    await signin(pc, clock)
    monkeypatch.setattr(settings, "platform_allowed_cidrs", "10.0.0.0/8")
    assert (await pc.get("/api/platform/me")).status_code == 404  # test client is 127.0.0.1
    monkeypatch.setattr(settings, "platform_allowed_cidrs", "10.0.0.0/8, 127.0.0.0/8")
    assert (await pc.get("/api/platform/me")).status_code == 200
    monkeypatch.setattr(settings, "platform_allowed_cidrs", "203.0.113.0/24")
    xff = {"x-forwarded-for": "1.2.3.4, 203.0.113.9"}
    assert (await pc.get("/api/platform/me", headers=xff)).status_code == 404  # proxy header ignored unless trusted
    monkeypatch.setattr(settings, "platform_trust_proxy", True)
    assert (await pc.get("/api/platform/me", headers=xff)).status_code == 200  # right-most = what our proxy saw
    assert (await pc.get("/api/platform/me", headers={"x-forwarded-for": "203.0.113.9, 1.2.3.4"})).status_code == 404  # spoofed left entry


async def test_enrolment(pc, clock):
    tok = await operators.create_operator("op@tag.io", "Op")
    assert (await pc.post("/api/platform/enroll/begin", json={"token": "nope"})).status_code == 400
    begin = (await pc.post("/api/platform/enroll/begin", json={"token": tok})).json()
    secret = begin["secret"]
    assert begin["otpauth_uri"].startswith("otpauth://totp/") and f"secret={secret}" in begin["otpauth_uri"]
    done = lambda **o: pc.post("/api/platform/enroll/complete", json={"token": tok, "password": "a-long-operator-pw", "code": code(secret, clock)} | o)
    assert (await done(password="short")).status_code == 422
    assert (await done(code="000000" if code(secret, clock) != "000000" else "111111")).status_code == 422
    assert (await pc.post("/api/platform/login", json={"email": "op@tag.io", "password": "a-long-operator-pw", "code": code(secret, clock)})).status_code == 401  # pending
    r = await done()
    assert r.status_code == 200 and len(set(r.json()["recovery_codes"])) == 8
    assert (await done()).status_code == 400  # enrolment link is single use
    raw = await get_db().operators.find_one({"email": "op@tag.io"})
    assert secret not in repr(raw) and "a-long-operator-pw" not in repr(raw)  # MFA seed encrypted, password hashed
    assert not any(c.replace("-", "") in repr(raw) for c in r.json()["recovery_codes"])
    tok2 = await operators.create_operator("late@tag.io")
    await repo.update("operators", {"email": "late@tag.io"}, {"enroll_expires_at": now() - timedelta(seconds=1)})
    assert (await pc.post("/api/platform/enroll/begin", json={"token": tok2})).status_code == 400  # expired


async def test_every_login_failure_looks_the_same(pc, clock):
    secret, _ = await enrol(pc, clock)
    clock.tick()
    good = {"email": "op@tag.io", "password": "a-long-operator-pw", "code": code(secret, clock)}
    bad = [good | {"email": "nobody@tag.io"}, good | {"password": "wrong-password-xx"}, good | {"code": "123456" if good["code"] != "123456" else "654321"},
           good | {"code": None}, good | {"code": None, "recovery_code": "bad-code"}]
    rs = [await pc.post("/api/platform/login", json=b) for b in bad]
    assert {(r.status_code, r.text) for r in rs} == {(401, '{"detail":"Invalid credentials"}')}


async def test_lockout_blocks_even_correct_credentials(pc, clock):
    secret, _ = await enrol(pc, clock)
    for _ in range(operators.MAX_FAILURES):
        assert (await pc.post("/api/platform/login", json={"email": "op@tag.io", "password": "wrong-password-xx", "code": "000000"})).status_code == 401
    clock.tick()
    good = {"email": "op@tag.io", "password": "a-long-operator-pw", "code": code(secret, clock)}
    assert (await pc.post("/api/platform/login", json=good)).status_code == 401  # locked
    await repo.update("operators", {"email": "op@tag.io"}, {"locked_until": now() - timedelta(seconds=1)})  # time passes
    assert (await pc.post("/api/platform/login", json=good)).status_code == 200
    actions = [a["action"] for a in await repo.find("platform_audit")]
    assert actions.count("login.fail") == operators.MAX_FAILURES and "login.locked" in actions


async def test_codes_cannot_be_replayed_and_recovery_codes_are_single_use(pc, clock):
    secret, recovery = await enrol(pc, clock)
    clock.tick()
    creds = {"email": "op@tag.io", "password": "a-long-operator-pw"}
    c = code(secret, clock)
    assert (await pc.post("/api/platform/login", json=creds | {"code": c})).status_code == 200
    assert (await pc.post("/api/platform/login", json=creds | {"code": c})).status_code == 401  # same code again
    r = await pc.post("/api/platform/login", json=creds | {"recovery_code": recovery[0].upper()})
    assert r.status_code == 200 and r.json()["recovery_codes_left"] == 7
    assert (await pc.post("/api/platform/login", json=creds | {"recovery_code": recovery[0]})).status_code == 401


async def test_session_cookie_and_csrf_header(pc, clock):
    secret, _ = await enrol(pc, clock)
    clock.tick()
    r = await pc.post("/api/platform/login", json={"email": "op@tag.io", "password": "a-long-operator-pw", "code": code(secret, clock)})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=strict" in sc and "path=/api/platform" in sc and "max-age=1800" in sc
    assert "token" not in r.json() and r.headers["cache-control"] == "no-store"
    no_hdr = {"x-requested-with": ""}
    assert (await pc.post("/api/platform/tenants", json={"name": "X", "admin_email": "x@x.com"}, headers=no_hdr)).status_code == 403
    assert (await pc.post("/api/platform/login", json={}, headers=no_hdr)).status_code == 403
    assert (await pc.get("/api/platform/me", headers=no_hdr)).status_code == 200  # reads don't need it


async def test_platform_and_tenant_tokens_are_never_interchangeable(pc, clock):
    await signin(pc, clock)
    cookie = pc.cookies.get("tag_platform")
    tid = await make_tenant("A")
    u = await add_user(tid, "a@a.com", "tenant_admin")
    tenant_tok = make_token(u["user_id"], u["membership_id"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=H) as other:
        other.cookies.set("tag_platform", tenant_tok, domain="t.local", path="/api/platform")
        assert (await other.get("/api/platform/me")).status_code == 401
        assert (await other.get("/api/platform/me", headers={"Authorization": f"Bearer {tenant_tok}"})).status_code == 401
        assert (await other.get("/api/auth/me", headers={"Authorization": f"Bearer {cookie}"})).status_code == 401  # platform token on tenant API
        op = await repo.find_one("operators", {"email": "op@tag.io"})
        for forged in [
            jwt.encode({"sub": op["_id"], "aud": "tag-platform", "typ": "platform", "ep": op["session_epoch"], "exp": now() + timedelta(minutes=5)}, "dev-insecure-secret-do-not-use-in-production-0123456789", algorithm="HS256"),  # tenant secret
            jwt.encode({"sub": op["_id"], "aud": "tag", "typ": "platform", "ep": op["session_epoch"], "exp": now() + timedelta(minutes=5)}, operators._psecret(), algorithm="HS256"),  # wrong audience
            jwt.encode({"sub": op["_id"], "aud": "tag-platform", "typ": "platform", "ep": op["session_epoch"], "exp": now() - timedelta(minutes=1)}, operators._psecret(), algorithm="HS256"),  # expired
            cookie[:-2] + ("aa" if not cookie.endswith("aa") else "bb"),  # tampered
        ]:
            other.cookies.set("tag_platform", forged, domain="t.local", path="/api/platform")
            assert (await other.get("/api/platform/me")).status_code == 401


async def test_reset_and_disable_end_sessions_immediately(pc, clock):
    await signin(pc, clock)
    assert (await pc.get("/api/platform/me")).status_code == 200
    await operators.reset_operator("op@tag.io")
    assert (await pc.get("/api/platform/me")).status_code == 401
    await signin(pc, clock, "two@tag.io")
    await operators.disable_operator("two@tag.io")
    assert (await pc.get("/api/platform/me")).status_code == 401


async def test_suspend_and_resume_need_a_fresh_code(pc, clock, client):
    secret = await signin(pc, clock)
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert (await pc.post(f"/api/platform/tenants/{tid}/suspend", json={})).status_code == 422
    assert (await pc.post(f"/api/platform/tenants/{tid}/suspend", json={"code": "000000"})).status_code == 403
    assert (await pc.post(f"/api/platform/tenants/{tid}/suspend", json={"code": code(secret, clock)})).status_code == 403  # the login code, replayed
    clock.tick()
    assert (await pc.post(f"/api/platform/tenants/{tid}/suspend", json={"code": code(secret, clock)})).status_code == 200
    assert (await client.post("/api/auth/login", json={"email": "a@a.com", "password": PW})).status_code == 401  # company locked out
    clock.tick()
    assert (await pc.post(f"/api/platform/tenants/{tid}/resume", json={"code": code(secret, clock)})).status_code == 200
    assert (await client.post("/api/auth/login", json={"email": "a@a.com", "password": PW})).status_code == 200
    clock.tick()
    assert (await pc.post("/api/platform/tenants/t999/suspend", json={"code": code(secret, clock)})).status_code == 404
    actions = [a["action"] for a in await repo.find("platform_audit")]
    assert "stepup.fail" in actions and "tenant.suspend" in actions and "tenant.resume" in actions


async def test_onboard_a_company_end_to_end(pc, clock, client):
    await signin(pc, clock)
    assert (await pc.post("/api/platform/tenants", json={"name": "Acme", "admin_email": "not-an-email"})).status_code == 422
    r = await pc.post("/api/platform/tenants", json={"name": "Acme", "admin_email": "Boss@Acme.com", "admin_name": "Boss"})
    assert r.status_code == 201
    url = urlparse(r.json()["invite_url"])
    assert url.path == "/accept-invite"
    tok = parse_qs(url.query)["token"][0]
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": PW})).status_code == 200
    h = await login(client, "boss@acme.com")
    me = (await client.get("/api/auth/me", headers=h)).json()
    assert me["tenant"]["name"] == "Acme" and me["role"] == "tenant_admin"
    for method, path in [("GET", "/api/platform/me"), ("GET", "/api/platform/tenants"), ("POST", f"/api/platform/tenants/{me['tenant']['id']}/suspend")]:
        assert (await client.request(method, path, headers=h | H, json={"code": "000000"})).status_code == 401  # tenant admin != operator
    tid = r.json()["tenant"]["id"]
    detail = (await pc.get(f"/api/platform/tenants/{tid}")).json()
    assert detail["members_list"][0]["email"] == "boss@acme.com" and detail["members_list"][0]["status"] == "active"


async def test_reissue_invite_from_the_dashboard(pc, clock, client):
    await signin(pc, clock)
    r = (await pc.post("/api/platform/tenants", json={"name": "Acme", "admin_email": "boss@acme.com"})).json()
    old = parse_qs(urlparse(r["invite_url"]).query)["token"][0]
    mid = (await pc.get(f"/api/platform/tenants/{r['tenant']['id']}")).json()["members_list"][0]["id"]
    new = parse_qs(urlparse((await pc.post(f"/api/platform/tenants/{r['tenant']['id']}/members/{mid}/reissue-invite")).json()["invite_url"]).query)["token"][0]
    assert (await client.post("/api/auth/accept-invite", json={"token": old, "password": PW})).status_code == 400
    assert (await client.post("/api/auth/accept-invite", json={"token": new, "password": PW})).status_code == 200
    assert (await pc.post(f"/api/platform/tenants/{r['tenant']['id']}/members/{mid}/reissue-invite")).status_code == 409  # now active
    assert (await pc.post(f"/api/platform/tenants/t999/members/{mid}/reissue-invite")).status_code == 409  # not in that tenant


async def test_reissue_is_only_for_a_company_still_waiting_for_its_first_admin(pc, clock):
    """Otherwise the operator would get a working login into a running company, i.e. its data. Their own admin re-invites."""
    await signin(pc, clock)
    tid = await make_tenant("A", demo=True)
    await add_user(tid, "boss@a.com", "tenant_admin")
    with repo.platform():
        await invite_member(tid, "rec@a.com", "Rec", "recruiter")
        await invite_member(tid, "admin2@a.com", "Admin2", "tenant_admin")
    members = {m["email"]: m["id"] for m in (await pc.get(f"/api/platform/tenants/{tid}")).json()["members_list"]}
    for email in ("rec@a.com", "admin2@a.com"):
        r = await pc.post(f"/api/platform/tenants/{tid}/members/{members[email]}/reissue-invite")
        assert r.status_code == 409 and "ask them to re-invite" in r.json()["detail"]
    assert "tenant.create" not in [a["action"] for a in await repo.find("platform_audit")]
    assert not [a for a in await repo.find("platform_audit") if a["action"] == "invite.reissue"]


async def test_logout_revokes_the_session_everywhere(pc, clock):
    await signin(pc, clock)
    stolen = pc.cookies.get("tag_platform")
    assert (await pc.post("/api/platform/logout")).status_code == 200
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=H) as other:
        other.cookies.set("tag_platform", stolen, domain="t.local", path="/api/platform")
        assert (await other.get("/api/platform/me")).status_code == 401  # a copied cookie is dead too


async def test_a_changed_encryption_key_fails_closed_not_500(pc, clock, monkeypatch):
    secret, _ = await enrol(pc, clock)
    clock.tick()
    monkeypatch.setattr(settings, "platform_totp_key", Fernet.generate_key().decode())
    r = await pc.post("/api/platform/login", json={"email": "op@tag.io", "password": "a-long-operator-pw", "code": code(secret, clock)})
    assert r.status_code == 401


async def test_reopening_the_enrolment_page_keeps_the_same_key(pc, clock):
    tok = await operators.create_operator("op@tag.io")
    a = (await pc.post("/api/platform/enroll/begin", json={"token": tok})).json()["secret"]
    b = (await pc.post("/api/platform/enroll/begin", json={"token": tok})).json()["secret"]
    assert a == b  # a second tab must not silently invalidate the key the first one showed


async def test_operators_see_metadata_only(pc, clock):
    await signin(pc, clock)
    tid = await make_tenant("A", demo=True)
    await add_user(tid, "a@a.com", "tenant_admin")
    with repo.tenant_context(tid):
        names = [c["name"] for c in await repo.find("candidates")] + [m["email"] for m in await repo.find("messages")]
    lst = await pc.get("/api/platform/tenants")
    det = await pc.get(f"/api/platform/tenants/{tid}")
    assert lst.json()["items"][0]["candidates"] == 3 and det.json()["members_by_status"]["active"] == 1
    body = lst.text + det.text + (await pc.get("/api/platform/me")).text + (await pc.get("/api/platform/audit")).text
    assert names and not any(n in body for n in names)
    assert not re.search(r"password|hash|secret|totp|recovery_hashes|token", body.replace("recovery_codes_left", "").replace('"factor":"totp"', ""))  # which factor was used is fine; no secrets


async def test_audit_records_who_what_where(pc, clock):
    await signin(pc, clock)
    await pc.post("/api/platform/tenants", json={"name": "Acme", "admin_email": "boss@acme.com"})
    rows = (await pc.get("/api/platform/audit")).json()["items"]
    assert [r["action"] for r in rows][:3] == ["tenant.create", "login.ok", "operator.enrol"]
    assert all(r["ip"] == "127.0.0.1" and r["operator_email"] == "op@tag.io" for r in rows)
    assert (await pc.delete("/api/platform/audit")).status_code in (404, 405)


def test_the_platform_api_surface_is_exactly_this():
    """No route may create, promote or manage operators, or read tenant business data. New routes must be added here deliberately."""
    got = {(m, r.path) for r in operators.router.routes for m in r.methods}
    assert got == {
        ("POST", "/api/platform/enroll/begin"), ("POST", "/api/platform/enroll/complete"), ("POST", "/api/platform/login"),
        ("POST", "/api/platform/logout"), ("GET", "/api/platform/me"), ("GET", "/api/platform/tenants"), ("POST", "/api/platform/tenants"),
        ("GET", "/api/platform/tenants/{tenant_id}"), ("POST", "/api/platform/tenants/{tenant_id}/members/{mid}/reissue-invite"),
        ("POST", "/api/platform/tenants/{tenant_id}/suspend"), ("POST", "/api/platform/tenants/{tenant_id}/resume"), ("GET", "/api/platform/audit"),
    }


def test_enabled_dashboard_refuses_to_start_misconfigured(monkeypatch):
    monkeypatch.setattr(settings, "platform_enabled", True)
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "jwt_secret", "x" * 40)
    monkeypatch.setattr(settings, "platform_totp_key", "")
    monkeypatch.setattr(settings, "platform_jwt_secret", "")
    with pytest.raises(RuntimeError):
        operators.check_config()
    monkeypatch.setattr(settings, "platform_jwt_secret", "x" * 40)  # same as JWT_SECRET
    with pytest.raises(RuntimeError):
        operators.check_config()
    monkeypatch.setattr(settings, "platform_jwt_secret", "y" * 40)
    with pytest.raises(RuntimeError):
        operators.check_config()  # still no TOTP key
    monkeypatch.setattr(settings, "platform_totp_key", Fernet.generate_key().decode())
    operators.check_config()
    monkeypatch.setattr(settings, "platform_allowed_cidrs", "not-a-network")
    with pytest.raises(ValueError):
        operators.check_config()
    monkeypatch.setattr(settings, "platform_allowed_cidrs", "")
    monkeypatch.setattr(settings, "environment", "development")  # a dev-mode backend may still point at a production database
    monkeypatch.setattr(settings, "platform_jwt_secret", "")
    with pytest.raises(RuntimeError):
        operators.check_config()  # no source-code fallback secret, even in development
    monkeypatch.setattr(settings, "platform_jwt_secret", "short")
    with pytest.raises(RuntimeError):
        operators.check_config()
    monkeypatch.setattr(settings, "platform_enabled", False)
    operators.check_config()  # off: nothing required
