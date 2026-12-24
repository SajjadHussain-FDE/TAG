"""Shared test setup: tenants, users, logged-in clients."""
import httpx

from app import repo
from app.auth import hash_password
from app.db import new_global_id, new_id, now
from app.main import app
from app.tenants import create_tenant

PW = "correct horse battery"


async def add_user(tenant_id: str, email: str, role: str = "recruiter", password: str = PW) -> dict:
    """An ACTIVE member (bypasses the invite flow). Reuses the user if the email already exists (multi-tenant users)."""
    user = await repo.find_one("users", {"email": email})
    if not user:
        user = {"_id": await new_global_id("u"), "email": email, "name": email.split("@")[0], "password_hash": hash_password(password),
                "status": "active", "last_login_at": None, "created_at": now()}
        await repo.insert("users", user)
    with repo.tenant_context(tenant_id):
        mid = await new_id("mb")
        await repo.insert("memberships", {"_id": mid, "user_id": user["_id"], "role": role, "status": "active", "created_at": now()})
    return {"user_id": user["_id"], "membership_id": mid, "email": email, "tenant_id": tenant_id}


async def make_tenant(name: str) -> str:
    return (await create_tenant(name))["_id"]


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def login(client: httpx.AsyncClient, email: str, password: str = PW, tenant_id: str | None = None) -> dict:
    """POST /login and return Authorization headers."""
    r = await client.post("/api/auth/login", json={"email": email, "password": password, "tenant_id": tenant_id})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}
