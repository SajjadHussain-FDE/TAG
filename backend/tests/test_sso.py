"""Google/Microsoft sign-in against a FAKE identity provider: a locally generated RSA key signs the id_tokens and the token
exchange / JWKS lookup are replaced, so nothing here talks to the internet. The security-critical part is who an identity may map to."""
import time
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import jwt
import pymongo.errors
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import repo, sso
from app.auth import make_token, _secret
from app.config import settings
from app.db import now
from app.members import invite_member
from tests.helpers import PW, add_user, make_tenant

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CID = {"google": "gid", "microsoft": "mid"}


@pytest.fixture
def idp(monkeypatch):
    for p, cid in CID.items():
        monkeypatch.setattr(settings, f"{p}_client_id", cid)
        monkeypatch.setattr(settings, f"{p}_client_secret", "secret")
    monkeypatch.setattr(sso, "_signing_key", lambda provider, token: KEY.public_key())


@pytest.fixture
def flow(idp, client, monkeypatch):
    """Runs start -> (fake provider) -> callback and returns the callback response. Knobs simulate every kind of attack."""
    async def run(provider="google", invite=None, state=None, keep_cookie=True, key=KEY, query=None, **over):
        r = await client.get(f"/api/auth/sso/{provider}/start", params={"invite": invite} if invite else None)
        assert r.status_code == 302
        q = parse_qs(urlparse(r.headers["location"]).query)
        t = int(time.time())
        c = {"aud": CID[provider], "sub": "S1", "iat": t, "exp": t + 3600, "nonce": q["nonce"][0], "email": "a@a.com", "name": "A"}
        if provider == "google":
            c |= {"iss": "https://accounts.google.com", "email_verified": True}
        else:
            c |= {"tid": "tidA"}
        c |= over
        if provider == "microsoft" and "iss" not in over:
            c["iss"] = f"https://login.microsoftonline.com/{c['tid']}/v2.0"
        c = {k: v for k, v in c.items() if v is not None}
        token = jwt.encode(c, key, algorithm="RS256")

        async def fake_exchange(prov, code, verifier):
            return token
        monkeypatch.setattr(sso, "_exchange", fake_exchange)
        if not keep_cookie:
            client.cookies.clear()
        return await client.get(f"/api/auth/sso/{provider}/callback", params=query or {"code": "c", "state": state or q["state"][0]})
    return run


def error_of(r) -> str | None:
    assert r.status_code == 303
    loc = urlparse(r.headers["location"])
    return parse_qs(loc.query).get("sso_error", [None])[0] if loc.path == "/login" else None


def handoff_of(r) -> str:
    assert error_of(r) is None, r.headers["location"]
    loc = urlparse(r.headers["location"])
    assert loc.path == "/sso-complete"
    return loc.fragment.removeprefix("t=")


async def finish(client, r, tenant_id=None):
    return await client.post("/api/auth/sso/session", json={"t": handoff_of(r), "tenant_id": tenant_id})


async def users():
    with repo.platform():
        return await repo.find("users")


async def test_providers_and_start(client, idp, monkeypatch):
    assert (await client.get("/api/auth/providers")).json() == {"google": True, "microsoft": True}
    monkeypatch.setattr(settings, "microsoft_client_secret", "")
    assert (await client.get("/api/auth/providers")).json() == {"google": True, "microsoft": False}
    assert (await client.get("/api/auth/sso/microsoft/start")).status_code == 404  # half-configured = off
    assert (await client.get("/api/auth/sso/nope/start")).status_code == 404
    r = await client.get("/api/auth/sso/google/start")
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["response_type"] == ["code"] and q["client_id"] == ["gid"]
    assert q["redirect_uri"] == ["http://localhost:5173/api/auth/sso/google/callback"] and q["state"] and q["nonce"]
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=lax" in r.headers["set-cookie"].lower()


async def test_google_verified_email_signs_in_and_links(client, flow):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com", "tenant_admin")
    r = await finish(client, await flow("google"))
    assert r.status_code == 200 and r.json()["tenant"]["id"] == tid and r.json()["role"] == "tenant_admin"
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.json()["user"]["email"] == "a@a.com"
    assert (await users())[0]["identities"][0]["sub"] == "S1"
    with repo.tenant_context(tid):
        actions = {(a["action"], a["meta"].get("via")) for a in await repo.find("audit_log")}
    assert ("login", "sso:google") in actions and any(a == "sso_link" for a, _ in actions)


async def test_linked_identity_survives_an_email_change_at_the_provider(client, flow):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert (await finish(client, await flow("google"))).status_code == 200
    r = await finish(client, await flow("google", email="renamed@elsewhere.com", email_verified=False))
    assert r.status_code == 200 and r.json()["user"]["email"] == "a@a.com"


@pytest.mark.parametrize("over", [{"email_verified": False}, {"email_verified": None}, {"email_verified": "true"}, {"email": "ghost@a.com"}, {"email": None}])
async def test_unverified_or_unknown_email_is_refused_and_creates_nobody(client, flow, over):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert error_of(await flow("google", **over)) == "no_account"
    us = await users()
    assert len(us) == 1 and not us[0].get("identities")


async def test_microsoft_email_alone_is_never_trusted(client, flow):
    """nOAuth: any directory admin can put someone else's address in `email`. Only xms_edov makes it count."""
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert error_of(await flow("microsoft")) == "no_account"
    assert error_of(await flow("microsoft", xms_edov=False)) == "no_account"
    assert (await finish(client, await flow("microsoft", xms_edov=True))).status_code == 200


async def test_same_microsoft_sub_in_another_directory_is_a_different_identity(client, flow):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert (await finish(client, await flow("microsoft", xms_edov=True, tid="tidA"))).status_code == 200
    assert error_of(await flow("microsoft", tid="tidB", email="other@b.com")) == "no_account"  # same sub, other tid: not linked
    assert (await finish(client, await flow("microsoft", tid="tidA", email="x@x.com"))).status_code == 200  # the linked one


async def test_microsoft_issuer_must_be_the_tokens_own_directory(client, flow):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert error_of(await flow("microsoft", xms_edov=True, iss="https://login.microsoftonline.com/tidEVIL/v2.0")) == "bad_token"
    assert error_of(await flow("microsoft", xms_edov=True, tid="9188040d-6c67-4c5b-b112-36a304b66dad")) == "bad_token"  # personal accounts
    assert error_of(await flow("microsoft", xms_edov=True, tid=None, iss="https://login.microsoftonline.com/v2.0")) == "bad_token"


@pytest.mark.parametrize("over,key", [
    ({"nonce": "wrong"}, KEY), ({"aud": "someone-elses-app"}, KEY), ({"exp": int(time.time()) - 600}, KEY),
    ({}, OTHER_KEY),  # signed by a key the provider never published
    ({"iss": "https://evil.example"}, KEY),
])
async def test_forged_or_mismatched_id_tokens_are_refused(client, flow, over, key):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert error_of(await flow("google", key=key, **over)) == "bad_token"
    assert not (await users())[0].get("identities")


async def test_state_and_cookie_checks(client, flow):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert error_of(await flow("google", state="attacker-chosen")) == "bad_state"
    assert error_of(await flow("google", keep_cookie=False)) == "expired"  # callback opened in a different browser
    assert error_of(await flow("google", query={"error": "access_denied", "state": "x"})) in ("bad_state", "denied")
    r = await flow("google", query={"code": "", "state": None})  # no state at all
    assert error_of(r) in ("bad_state", "denied")


async def test_provider_denied(client, flow, idp):
    r = await client.get("/api/auth/sso/google/start")
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    cb = await client.get("/api/auth/sso/google/callback", params={"error": "access_denied", "state": state})
    assert error_of(cb) == "denied"


async def test_cookie_for_one_provider_cannot_complete_another(client, flow, idp):
    r = await client.get("/api/auth/sso/google/start")
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    cb = await client.get("/api/auth/sso/microsoft/callback", params={"code": "c", "state": state})
    assert error_of(cb) == "bad_state"


async def test_invite_via_sso_links_and_activates_without_a_password(client, flow):
    tid = await make_tenant("A")
    with repo.platform():
        tok = await invite_member(tid, "new@a.com", "New", "recruiter")
    r = await finish(client, await flow("google", invite=tok, email="new@a.com"))
    assert r.status_code == 200 and r.json()["role"] == "recruiter"
    assert (await client.post("/api/auth/login", json={"email": "new@a.com", "password": PW})).status_code == 401  # SSO-only account
    assert error_of(await flow("google", invite=tok, email="new@a.com")) == "invite_invalid"  # single use


@pytest.mark.parametrize("provider,over", [("google", {"email_verified": False}), ("google", {"email_verified": None}), ("microsoft", {}), ("microsoft", {"xms_edov": False})])
async def test_invite_needs_a_provider_verified_email_too(client, flow, provider, over):
    """The invite token alone is not proof of identity: the inviting admin holds it."""
    tid = await make_tenant("A")
    with repo.platform():
        tok = await invite_member(tid, "new@a.com", "New", "recruiter")
    assert error_of(await flow(provider, invite=tok, email="new@a.com", **over)) == "email_unverified"
    us = await users()
    assert not us[0].get("identities")
    with repo.platform():
        assert (await repo.find("memberships"))[0]["status"] == "invited"


async def test_admin_cannot_hijack_another_tenants_user_via_an_invite(client, flow):
    """Tenant B's admin invites an existing tenant-A user (users are global) and holds the token; an attacker-controlled
    directory that merely CLAIMS the victim's address must not get linked to the victim."""
    ta, tb = await make_tenant("A"), await make_tenant("B")
    await add_user(ta, "victim@x.com")
    with repo.platform():
        tok = await invite_member(tb, "victim@x.com", "Victim", "tenant_admin")
    assert error_of(await flow("microsoft", invite=tok, email="victim@x.com", tid="attacker-dir")) == "email_unverified"
    assert error_of(await flow("google", invite=tok, email="victim@x.com", email_verified=False)) == "email_unverified"
    assert not (await users())[0].get("identities")  # nothing attached to the victim
    # the real victim (provider-verified) can still accept it
    assert (await finish(client, await flow("microsoft", invite=tok, email="victim@x.com", xms_edov=True, sub="REAL"))).status_code == 409  # now in A and B


async def test_providers_stay_off_in_production_with_a_localhost_base_url(client, idp, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    assert (await client.get("/api/auth/providers")).json() == {"google": False, "microsoft": False}
    monkeypatch.setattr(settings, "public_base_url", "https://app.example.com")
    assert (await client.get("/api/auth/providers")).json() == {"google": True, "microsoft": True}


async def test_invite_for_a_different_email_is_refused(client, flow):
    tid = await make_tenant("A")
    with repo.platform():
        tok = await invite_member(tid, "new@a.com", "New", "recruiter")
    assert error_of(await flow("google", invite=tok, email="someone.else@a.com")) == "email_mismatch"  # verified, but not the invited address
    assert error_of(await flow("google", invite="not-a-token", email="new@a.com")) == "invite_invalid"
    with repo.platform():
        assert (await repo.find("memberships"))[0]["status"] == "invited"  # untouched


async def test_one_identity_cannot_belong_to_two_users(client, flow):
    tid = await make_tenant("A")
    await add_user(tid, "a@a.com")
    assert (await finish(client, await flow("google"))).status_code == 200  # S1 now belongs to a@a.com
    with repo.platform():
        tok = await invite_member(tid, "b@a.com", "B", "recruiter")
    assert error_of(await flow("google", invite=tok, email="b@a.com")) == "identity_in_use"
    await repo.ensure_indexes()  # backstop: even a buggy caller cannot store it twice
    b = next(u for u in await users() if u["email"] == "b@a.com")
    a = next(u for u in await users() if u["email"] == "a@a.com")
    with pytest.raises(pymongo.errors.DuplicateKeyError):
        await repo.update("users", {"_id": b["_id"]}, {"identities": a["identities"]})


async def test_deactivated_and_suspended_are_refused_like_password_login(client, flow):
    ta, tb = await make_tenant("A"), await make_tenant("B")
    m = await add_user(ta, "a@a.com")
    await add_user(tb, "b@b.com")
    assert (await finish(client, await flow("google"))).status_code == 200  # links a@a.com
    assert (await finish(client, await flow("google", sub="S2", email="b@b.com"))).status_code == 200
    with repo.tenant_context(ta):
        await repo.update("memberships", {"_id": m["membership_id"]}, {"status": "deactivated"})
    assert (await finish(client, await flow("google"))).status_code == 401
    await repo.update("tenants", {"_id": tb}, {"status": "suspended"})
    assert (await finish(client, await flow("google", sub="S2", email="b@b.com"))).status_code == 401
    await repo.update("users", {"_id": m["user_id"]}, {"status": "disabled"})
    assert error_of(await flow("google")) == "no_account"


async def test_multi_tenant_user_must_choose_and_cannot_pick_a_foreign_tenant(client, flow):
    ta, tb, tc = await make_tenant("A"), await make_tenant("B"), await make_tenant("C")
    await add_user(ta, "a@a.com")
    await add_user(tb, "a@a.com")
    await add_user(tc, "z@z.com")
    r = await flow("google")
    first = await client.post("/api/auth/sso/session", json={"t": handoff_of(r)})
    assert first.status_code == 409 and {t["id"] for t in first.json()["detail"]["tenants"]} == {ta, tb}
    assert (await client.post("/api/auth/sso/session", json={"t": handoff_of(r), "tenant_id": tc})).status_code == 401  # not theirs
    ok = await client.post("/api/auth/sso/session", json={"t": handoff_of(r), "tenant_id": tb})
    assert ok.status_code == 200 and ok.json()["tenant"]["id"] == tb


async def test_handoff_and_session_tokens_are_not_interchangeable(client, flow):
    tid = await make_tenant("A")
    u = await add_user(tid, "a@a.com")
    handoff = handoff_of(await flow("google"))
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {handoff}"})).status_code == 401  # not an API token
    session = make_token(u["user_id"], u["membership_id"])
    assert (await client.post("/api/auth/sso/session", json={"t": session})).status_code == 401  # not a hand-off token
    assert (await client.post("/api/auth/sso/session", json={"t": handoff + "x"})).status_code == 401  # tampered
    assert (await client.post("/api/auth/sso/session", json={"t": "garbage"})).status_code == 401
    expired = jwt.encode({"sub": u["user_id"], "purpose": "sso", "via": "google", "exp": now() - timedelta(minutes=1)}, _secret(), algorithm="HS256")
    assert (await client.post("/api/auth/sso/session", json={"t": expired})).status_code == 401
    assert (await client.post("/api/auth/sso/session", json={"t": handoff})).status_code == 200  # the real one still works
