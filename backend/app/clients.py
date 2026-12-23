"""Clients (the companies we recruit for) and their contacts (the existing `hiring_managers`). Managers/admins only; recruiters see a client's
name on the jobs shared with them."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import repo, workflow
from .activity import audit
from .auth import require_cap
from .db import new_id, now, ser

router = APIRouter(prefix="/api/clients", dependencies=[Depends(require_cap("jobs.manage"))])


class ClientIn(BaseModel):
    name: str
    industry: str = ""
    notes: str = ""
    default_flow_id: str | None = None  # a saved flow; its new jobs start on it


class ClientPatch(BaseModel):
    name: str | None = None
    industry: str | None = None
    notes: str | None = None
    status: Literal["active", "inactive"] | None = None
    default_flow_id: str | None = None  # "default" = company default


class ContactIn(BaseModel):
    name: str
    email: str


async def _client(cid: str) -> dict:
    c = await repo.get("clients", cid)
    if not c:
        raise HTTPException(404, "Client not found")
    return c


async def _taken(name: str, except_id: str | None = None) -> bool:
    return any(c["_id"] != except_id and c["name"].lower() == name.lower() for c in await repo.find("clients"))  # shortcut: scans the tenant's clients (tens, not millions)


@router.get("")
async def list_clients():
    rows = await repo.find("clients", sort=("name", 1))
    ids = [c["_id"] for c in rows]
    contacts = await repo.find("hiring_managers", {"client_id": {"$in": ids}})
    jobs = await repo.find("jobs", {"client_id": {"$in": ids}})
    return [{**ser(c), "contacts": [ser(h) for h in contacts if h["client_id"] == c["_id"]], "jobs": sum(j["client_id"] == c["_id"] for j in jobs)} for c in rows]


@router.post("", status_code=201)
async def create_client(body: ClientIn):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "A client needs a name")
    if await _taken(name):
        raise HTTPException(409, "A client with that name already exists")
    cid = await new_id("cl")
    await repo.insert("clients", {"_id": cid, "name": name, "industry": body.industry.strip(), "notes": body.notes, "status": "active", "created_at": now(),
                                  "default_flow_id": await workflow.ref(body.default_flow_id)})
    await audit("client.create", "client", cid, {"name": name})
    return ser(await repo.get("clients", cid))


@router.patch("/{cid}")
async def patch_client(cid: str, body: ClientPatch):
    await _client(cid)
    fields = body.model_dump(exclude_none=True)
    if "default_flow_id" in fields:
        fields["default_flow_id"] = await workflow.ref(fields["default_flow_id"])
    if "name" in fields:
        fields["name"] = fields["name"].strip()
        if not fields["name"]:
            raise HTTPException(422, "A client needs a name")
        if await _taken(fields["name"], cid):
            raise HTTPException(409, "A client with that name already exists")
        await repo.update_many("jobs", {"client_id": cid}, {"client_name": fields["name"]})  # keep the denormalised name on jobs in step
    if fields:
        await repo.update("clients", {"_id": cid}, fields)
        await audit("client.update", "client", cid, fields)
    return {"ok": True}


@router.post("/{cid}/contacts", status_code=201)
async def add_contact(cid: str, body: ContactIn):
    await _client(cid)
    if not body.name.strip() or "@" not in body.email:
        raise HTTPException(422, "A contact needs a name and a valid email")
    hid = await new_id("h")
    await repo.insert("hiring_managers", {"_id": hid, "name": body.name.strip(), "email": body.email.strip().lower(), "client_id": cid})
    return {"id": hid}
