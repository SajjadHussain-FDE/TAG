"""Login, tokens, invites, and the guarantee that the tenant is never taken from the client."""
from datetime import timedelta

import jwt
import pytest

from app import members, repo, tenancy
from app.auth import make_token
from tests.helpers import PW, add_user, login, make_tenant


@pytest.fixture
async def two(client):
    a, b = await make_tenant("A"), await make_tenant("B")
    ua, ub = await add_user(a, "a@x.com"), await add_user(b, "b@x.com")
    return a, b, ua, ub


async def test_login_me_and_token_has_no_tenant_claim(client, two):
    a, _, ua, _ = two
    r = await client.post("/api/auth/login", json={"email": "A@x.com", "password": PW})  # email is case-insensitive
    assert r.status_code == 200 and r.json()["tenant"]["id"] == a and r.json()["role"] == "recruiter"
    claims = jwt.decode(r.json()["token"], options={"verify_signature": False})
    assert set(claims) == {"sub", "mid", "iat", "exp"}
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.json()["tenant"]["id"] == a


async def test_bad_logins_are_indistinguishable(client, two):
    msgs = set()
    for body in ({"email": "a@x.com", "password": "wrong-password"}, {"email": "nobody@x.com", "password": PW}):
        r = await client.post("/api/auth/login", json=body)
        assert r.status_code == 401
        msgs.add(r.text)
    await members.invite_member(two[0], "pending@x.com", "P", "recruiter")  # invited, no password yet
    r = await client.post("/api/auth/login", json={"email": "pending@x.com", "password": PW})
    assert r.status_code == 401
    msgs.add(r.text)
    assert len(msgs) == 1


async def test_protected_routes_reject_missing_forged_expired_tokens(client, two):
    a, _, ua, _ = two
    ok = make_token(ua["user_id"], ua["membership_id"])
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {ok}"})).status_code == 200
    forged = jwt.encode({"sub": ua["user_id"], "mid": ua["membership_id"], "exp": 9999999999}, "other-secret", algorithm="HS256")
    none_alg = jwt.encode({"sub": ua["user_id"], "mid": ua["membership_id"], "exp": 9999999999}, None, algorithm="none")
    expired = make_token(ua["user_id"], ua["membership_id"], ttl=timedelta(seconds=-5))
    for h in (None, "Bearer", "Bearer junk", f"Bearer {forged}", f"Bearer {none_alg}", f"Bearer {expired}", f"Basic {ok}"):
        r = await client.get("/api/auth/me", headers={"Authorization": h} if h else {})
        assert r.status_code == 401, h
    assert (await client.get("/health")).status_code == 200  # still public


async def test_token_for_someone_elses_membership_is_rejected(client, two):
    _, _, ua, ub = two
    swapped = make_token(ua["user_id"], ub["membership_id"])  # user A's sub with tenant B's membership
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {swapped}"})).status_code == 401


async def test_client_supplied_tenant_is_ignored(client, two):
    a, b, _, _ = two
    await add_user(a, "boss@x.com", "tenant_admin")
    h = await login(client, "boss@x.com")
    r = await client.get(f"/api/admin/members?tenant_id={b}", headers={**h, "X-Tenant-Id": b, "Tenant-Id": b})
    assert r.status_code == 200 and {m["email"] for m in r.json()["items"]} == {"a@x.com", "boss@x.com"}
    r = await client.post("/api/admin/members/invite", headers=h, json={"email": "m@x.com", "tenant_id": b})
    assert r.status_code == 201
    with repo.tenant_context(b):
        assert await repo.count("memberships") == 1  # nothing landed in B
    with repo.tenant_context(a):
        assert await repo.count("memberships") == 3


@pytest.mark.parametrize("breakage", ["membership", "user", "tenant"])
async def test_revocation_takes_effect_on_next_request(client, two, breakage):
    a, _, ua, _ = two
    h = await login(client, "a@x.com")
    assert (await client.get("/api/auth/me", headers=h)).status_code == 200
    with repo.platform():
        if breakage == "membership":
            await repo.update("memberships", {"_id": ua["membership_id"]}, {"status": "deactivated"})
        elif breakage == "user":
            await repo.update("users", {"_id": ua["user_id"]}, {"status": "disabled"})
        else:
            await repo.update("tenants", {"_id": a}, {"status": "suspended"})
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401
    r = await client.post("/api/auth/login", json={"email": "a@x.com", "password": PW})
    assert r.status_code == 401


async def test_user_in_two_tenants_must_choose_and_only_among_own(client, two):
    a, b, _, _ = two
    c = await make_tenant("C")
    await add_user(b, "a@x.com")  # same person (a@x.com) is also a member of B
    r = await client.post("/api/auth/login", json={"email": "a@x.com", "password": PW})
    assert r.status_code == 409 and {t["id"] for t in r.json()["detail"]["tenants"]} == {a, b}
    h = await login(client, "a@x.com", tenant_id=b)
    assert (await client.get("/api/auth/me", headers=h)).json()["tenant"]["id"] == b
    r = await client.post("/api/auth/login", json={"email": "a@x.com", "password": PW, "tenant_id": c})  # not a member of C
    assert r.status_code == 401


async def test_invite_accept_flow(client, two):
    a = two[0]
    tok = await members.invite_member(a, "New@X.com", "New", "recruiter")
    assert await members.invite_member(a, "new@x.com", "New", "recruiter") is None  # already a member
    assert (await client.post("/api/auth/login", json={"email": "new@x.com", "password": PW})).status_code == 401
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": "short"})).status_code == 422
    assert (await client.post("/api/auth/accept-invite", json={"token": "bogus", "password": PW})).status_code == 400
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": PW})).status_code == 200
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": PW})).status_code == 400  # single use
    h = await login(client, "new@x.com")
    assert (await client.get("/api/auth/me", headers=h)).status_code == 200


async def test_expired_invite_rejected(client, two):
    tok = await members.invite_member(two[0], "late@x.com", "L", "recruiter")
    with repo.platform():
        await repo.update("memberships", {"invite_token_hash": members.hash_token(tok)}, {"invite_expires_at": members.now() - timedelta(days=1)})
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": PW})).status_code == 400


async def test_invite_cannot_overwrite_existing_password(client, two):
    a, b, _, _ = two
    tok = await members.invite_member(b, "a@x.com", "A", "recruiter")  # existing user (member of A) invited to B
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": "attacker-chosen-pw"})).status_code == 200
    assert (await client.post("/api/auth/login", json={"email": "a@x.com", "password": "attacker-chosen-pw", "tenant_id": a})).status_code == 401
    await login(client, "a@x.com", tenant_id=a)  # original password still works


async def test_invalid_role_rejected(two):
    with pytest.raises(ValueError):
        await members.invite_member(two[0], "r@x.com", "R", "superuser")


async def test_context_does_not_leak_out_of_a_request(client, two):
    h = await login(client, "a@x.com")
    await client.get("/api/auth/me", headers=h)
    with pytest.raises(tenancy.NoTenantContext):
        await repo.count("memberships")
