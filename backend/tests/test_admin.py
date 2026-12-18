"""Tenant Admin: manages ONLY its own tenant's team; recruiters can't; the last admin can't be removed."""
import pytest

from app import repo
from tests.helpers import PW, add_user, login, make_tenant


@pytest.fixture
async def world(client):
    a, b = await make_tenant("A", demo=True), await make_tenant("B", demo=True)
    adm_a, rec_a = await add_user(a, "admin@a.com", "tenant_admin"), await add_user(a, "rec@a.com", "recruiter")
    adm_b, rec_b = await add_user(b, "admin@b.com", "tenant_admin"), await add_user(b, "rec@b.com", "recruiter")
    return {"a": a, "b": b, "adm_a": adm_a, "rec_a": rec_a, "adm_b": adm_b, "rec_b": rec_b,
            "H": await login(client, "admin@a.com"), "R": await login(client, "rec@a.com")}


async def test_recruiter_cannot_use_admin_api(client, world):
    w = world
    for method, path, kw in (("get", "/api/admin/members", {}), ("post", "/api/admin/members/invite", {"json": {"email": "x@y.com"}}),
                             ("patch", f"/api/admin/members/{w['rec_a']['membership_id']}", {"json": {"role": "tenant_admin"}}),
                             ("post", f"/api/admin/members/{w['rec_a']['membership_id']}/deactivate", {}),
                             ("delete", f"/api/admin/members/{w['rec_a']['membership_id']}", {}),
                             ("get", f"/api/admin/members/{w['rec_a']['membership_id']}/activity", {})):
        assert (await getattr(client, method)(path, headers=w["R"], **kw)).status_code == 403, path
    assert (await client.get("/api/admin/members")).status_code == 401


async def test_list_members_only_own_tenant_and_paginated(client, world):
    w = world
    r = (await client.get("/api/admin/members", headers=w["H"])).json()
    assert r["total"] == 2 and {m["email"] for m in r["items"]} == {"admin@a.com", "rec@a.com"} and "password_hash" not in str(r)
    r = (await client.get("/api/admin/members?limit=1&skip=1", headers=w["H"])).json()
    assert r["total"] == 2 and len(r["items"]) == 1 and r["limit"] == 1 and r["skip"] == 1
    assert (await client.get("/api/admin/members?limit=0", headers=w["H"])).status_code == 422
    assert (await client.get("/api/admin/members?limit=1000", headers=w["H"])).status_code == 422


async def test_admin_cannot_touch_another_tenants_members(client, world):
    w, h = world, world["H"]
    for mid in (w["rec_b"]["membership_id"], w["adm_b"]["membership_id"]):
        assert (await client.patch(f"/api/admin/members/{mid}", headers=h, json={"role": "recruiter"})).status_code == 404
        assert (await client.post(f"/api/admin/members/{mid}/deactivate", headers=h)).status_code == 404
        assert (await client.post(f"/api/admin/members/{mid}/reactivate", headers=h)).status_code == 404
        assert (await client.delete(f"/api/admin/members/{mid}", headers=h)).status_code == 404
        assert (await client.get(f"/api/admin/members/{mid}/activity", headers=h)).status_code == 404
    with repo.tenant_context(w["b"]):
        ms = await repo.find("memberships")
    assert len(ms) == 2 and all(m["status"] == "active" for m in ms) and {m["role"] for m in ms} == {"tenant_admin", "recruiter"}


async def test_invite_lands_in_own_tenant_even_if_body_names_another(client, world):
    w, h = world, world["H"]
    r = await client.post("/api/admin/members/invite", headers=h, json={"email": "new@a.com", "name": "New", "role": "recruiter", "tenant_id": w["b"]})
    assert r.status_code == 201 and r.json()["status"] == "invited" and r.json()["invite_token"]
    with repo.tenant_context(w["b"]):
        assert await repo.count("memberships") == 2
    with repo.tenant_context(w["a"]):
        assert await repo.count("memberships") == 3
    assert (await client.post("/api/admin/members/invite", headers=h, json={"email": "new@a.com"})).status_code == 409
    assert (await client.post("/api/admin/members/invite", headers=h, json={"email": "nope"})).status_code == 422
    assert (await client.post("/api/admin/members/invite", headers=h, json={"email": "z@a.com", "role": "platform_admin"})).status_code == 422
    # invitee accepts and signs in to A only
    tok = r.json()["invite_token"]
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": PW})).status_code == 200
    hn = await login(client, "new@a.com")
    assert (await client.get("/api/auth/me", headers=hn)).json()["tenant"]["id"] == w["a"]
    assert (await client.get("/api/admin/members", headers=hn)).status_code == 403  # default role is recruiter


async def test_role_change_deactivate_reactivate_remove(client, world):
    w, h, mid = world, world["H"], world["rec_a"]["membership_id"]
    assert (await client.patch(f"/api/admin/members/{mid}", headers=h, json={"role": "tenant_admin"})).status_code == 200
    assert (await client.get("/api/admin/members", headers=w["R"])).status_code == 200  # role change is effective immediately
    assert (await client.patch(f"/api/admin/members/{mid}", headers=h, json={"role": "recruiter"})).status_code == 200
    assert (await client.patch(f"/api/admin/members/{mid}", headers=h, json={"role": "root"})).status_code == 422

    assert (await client.post(f"/api/admin/members/{mid}/deactivate", headers=h)).status_code == 200
    assert (await client.get("/api/candidates", headers=w["R"])).status_code == 401  # their existing session dies at once
    assert (await client.post("/api/auth/login", json={"email": "rec@a.com", "password": PW})).status_code == 401
    assert (await client.post(f"/api/admin/members/{mid}/deactivate", headers=h)).status_code == 409
    assert (await client.post(f"/api/admin/members/{mid}/reactivate", headers=h)).status_code == 200
    await login(client, "rec@a.com")

    assert (await client.delete(f"/api/admin/members/{mid}", headers=h)).status_code == 200
    assert (await client.post("/api/auth/login", json={"email": "rec@a.com", "password": PW})).status_code == 401
    assert (await client.get("/api/admin/members", headers=h)).json()["total"] == 1


async def test_last_admin_is_protected(client, world):
    w, h, me = world, world["H"], world["adm_a"]["membership_id"]
    for call in (client.patch(f"/api/admin/members/{me}", headers=h, json={"role": "recruiter"}),
                 client.post(f"/api/admin/members/{me}/deactivate", headers=h),
                 client.delete(f"/api/admin/members/{me}", headers=h)):
        assert (await call).status_code == 409
    # with a second admin the first may step down
    assert (await client.patch(f"/api/admin/members/{w['rec_a']['membership_id']}", headers=h, json={"role": "tenant_admin"})).status_code == 200
    assert (await client.patch(f"/api/admin/members/{me}", headers=h, json={"role": "recruiter"})).status_code == 200


async def test_activity_monitoring_is_attributed_and_tenant_limited(client, world):
    w, h, R = world, world["H"], world["R"]
    cs = (await client.get("/api/candidates", headers=R)).json()["items"]
    cid = cs[0]["id"]
    assert (await client.patch(f"/api/candidates/{cid}/status", headers=R, json={"status": "offer"})).status_code == 200
    d = (await client.get(f"/api/candidates/{cid}", headers=R)).json()
    assert (await client.patch(f"/api/documents/{d['documents'][0]['id']}", headers=R, json={"received": True})).status_code == 200

    act = (await client.get(f"/api/admin/members/{w['rec_a']['membership_id']}/activity", headers=h)).json()
    texts = [a["text"] for a in act["activities"]["items"]]
    assert act["activities"]["total"] == 2 and any("-> offer" in t for t in texts) and act["last_login_at"]
    assert any(a["action"] == "login" for a in act["audit"]["items"])
    other = (await client.get(f"/api/admin/members/{w['adm_a']['membership_id']}/activity", headers=h)).json()
    assert other["activities"]["total"] == 0  # attribution is per user


async def test_multi_tenant_user_activity_does_not_bleed_across_tenants(client, world):
    w = world
    await add_user(w["b"], "rec@a.com", "recruiter")  # the same person also works for B
    hb = await login(client, "rec@a.com", tenant_id=w["b"])
    cid = (await client.get("/api/candidates", headers=hb)).json()["items"][0]["id"]
    await client.patch(f"/api/candidates/{cid}/status", headers=hb, json={"status": "hired"})
    act = (await client.get(f"/api/admin/members/{w['rec_a']['membership_id']}/activity", headers=w["H"])).json()
    assert act["activities"]["total"] == 0  # A's admin must not see what this person did for B


async def test_no_platform_surface_over_http():
    from app.main import app
    paths = set(app.openapi()["paths"])
    assert paths and not any("platform" in p or "tenants" in p for p in paths)
