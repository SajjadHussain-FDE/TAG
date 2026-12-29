"""The HTTP surface, pinned, and attacked with another tenant's ids."""
from app import repo
from app.db import get_db
from app.main import app
from tests.helpers import add_user, login, make_tenant

# Adding a route fails this until someone has decided how it is scoped (then add it here).
ROUTES = {
    "DELETE /api/admin/members/{mid}",
    "DELETE /api/jds",  # admin or manager; this team only (test_jds.py::test_clear_all)
    "DELETE /api/mailboxes/{mid}",
    "GET /api/admin/members",
    "GET /api/admin/members/{mid}/activity",
    "GET /api/auth/me",
    "GET /api/auth/providers",
    "GET /api/auth/sso/{provider}/callback",
    "GET /api/auth/sso/{provider}/start",
    "GET /api/jds",
    "GET /api/jds/{ref}",
    "POST /api/jds",
    "POST /api/jds/extract",
    "POST /api/jds/read-file",
    "POST /api/jds/{ref}/status",
    "GET /api/jds/members",  # Managers only (test_jds.py::test_private_workspaces)
    "POST /api/jds/{ref}/owner",
    "GET /api/team",  # Managers only; this company only
    "PUT /api/jds/{ref}",
    "GET /api/mailboxes",
    "GET /api/mailboxes/providers",
    "PATCH /api/admin/members/{mid}",
    "PATCH /api/mailboxes/{mid}",
    "POST /api/admin/members/invite",
    "POST /api/admin/members/{mid}/deactivate",
    "POST /api/admin/members/{mid}/reactivate",
    "POST /api/auth/accept-invite",
    "POST /api/auth/login",
    "POST /api/auth/sso/session",
    "POST /api/mailboxes/callback",
    "POST /api/mailboxes/connect/{provider}",
    "GET /api/resumes",
    "GET /api/resumes/{ref}",
    "GET /api/resumes/{ref}/file",
    "PATCH /api/resumes/{ref}",
    "POST /api/resumes/{ref}/retry",
    "PUT /api/resumes",
    "GET /api/matches/{jd}",
    "GET /api/matches/{jd}/{ref}",
    "POST /api/matches/{jd}/run",
    "POST /api/matches/{jd}/selection",
    "GET /api/format/{jd}",
    "POST /api/format/{jd}/run",
    "GET /api/format/{jd}/{ref}",
    "PATCH /api/format/{jd}/{ref}",
    "GET /api/format/{jd}/{ref}/file",
    "GET /api/format/{jd}/files",
    "GET /api/tracker/{jd}",
    "PATCH /api/tracker/{jd}/{ref}",
}


def test_every_route_is_accounted_for():
    got = {f"{m.upper()} {p}" for p, d in app.openapi()["paths"].items() if p.startswith("/api/") for m in d}
    assert got == ROUTES


async def test_another_tenants_ids_are_not_found_and_stay_untouched(client):
    a, b = await make_tenant("A"), await make_tenant("B")
    await add_user(a, "adm@a.com", "tenant_admin")
    bob = await add_user(b, "bob@b.com", "tenant_admin")
    with repo.tenant_context(b):
        await repo.insert("mailboxes", {"_id": f"{b}-mbx1", "owner_member_id": bob["membership_id"], "address": "bob@b.com", "status": "connected", "token_enc": "enc"})
    h = await login(client, "adm@a.com")

    async def snapshot():
        return [await get_db()[c].find({"tenant_id": b}).sort("_id").to_list(None) for c in ("memberships", "mailboxes", "audit_log")]
    before = await snapshot()
    mid, box = bob["membership_id"], f"{b}-mbx1"
    for method, path, kw in (("PATCH", f"/api/admin/members/{mid}", {"json": {"role": "recruiter"}}),
                             ("POST", f"/api/admin/members/{mid}/deactivate", {}),
                             ("DELETE", f"/api/admin/members/{mid}", {}),
                             ("GET", f"/api/admin/members/{mid}/activity", {}),
                             ("PATCH", f"/api/mailboxes/{box}", {"json": {"send_enabled": False}}),
                             ("DELETE", f"/api/mailboxes/{box}", {})):
        r = await client.request(method, path, headers=h, **kw)
        assert r.status_code == 404, (method, path, r.status_code)
    assert (await client.get("/api/mailboxes", headers=h)).json() == []
    assert await snapshot() == before
