"""Tenant lifecycle. Called via app/ops.py by the platform CLI and the operator dashboard; never by tenant-facing routes."""
from . import repo
from .db import new_global_id, now


async def create_tenant(name: str) -> dict:
    doc = {"_id": await new_global_id("t"), "name": name.strip(), "status": "active", "created_at": now()}
    await repo.insert("tenants", doc)  # tenants is a GLOBAL collection, no context needed
    return doc
