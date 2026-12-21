"""All collection access goes through here, so tenant isolation lives in exactly one place: scope().

Rules (enforced here, covered by tests/test_repo_scope.py):
- Tenant-owned collections are always filtered/stamped with the current tenant; no tenant in context -> NoTenantContext.
- GLOBAL collections (users, tenants, operators, platform_audit) are not tenant-owned.
- Only `platform()` (scripts, login lookup) bypasses scoping, and inserts there must name their tenant_id explicitly.
Nothing outside db.py / repo.py / scripts should call get_db().<collection> directly.
"""
import contextlib

from bson import ObjectId
from bson.errors import InvalidId
from gridfs.asynchronous import AsyncGridFSBucket

from . import tenancy
from .db import get_db, ref_of

GLOBAL = {"users", "tenants", "operators", "platform_audit"}  # operators = platform staff, never tenant users


@contextlib.contextmanager
def tenant_context(tenant_id: str, actor: str | None = None, member: tuple[str, str] | None = None):
    """Run a block (request, background job) as `tenant_id`. The tenant must come from a verified membership, never the client.
    `member` = (membership_id, role) of the caller; access.py needs it to scope what they may see (fails closed without it)."""
    t, a, m = tenancy.current_tenant.set(tenant_id), tenancy.current_actor.set(actor), tenancy.current_member.set(member)
    try:
        yield
    finally:
        tenancy.current_tenant.reset(t)
        tenancy.current_actor.reset(a)
        tenancy.current_member.reset(m)


@contextlib.contextmanager
def platform():
    """Unscoped access for platform tooling (scripts/) and pre-auth lookups. Never use from request handlers on tenant data."""
    p = tenancy.platform_mode.set(True)
    try:
        yield
    finally:
        tenancy.platform_mode.reset(p)


def scope(coll: str) -> dict:
    if coll in GLOBAL:
        return {}
    tenant = tenancy.current_tenant.get()
    if tenant:  # an explicit tenant ALWAYS wins, even inside platform(): platform() only means "no tenant required"
        return {"tenant_id": tenant}
    if tenancy.platform_mode.get():
        return {}
    raise tenancy.NoTenantContext("no tenant in context")


def _q(coll: str, q: dict | None) -> dict:
    return {**(q or {}), **scope(coll)}  # scope last: a caller-supplied tenant_id can never win


async def find(coll: str, q: dict | None = None, sort=("_id", 1), limit: int | None = None, skip: int = 0) -> list[dict]:
    return await get_db()[coll].find(_q(coll, q)).sort(*sort).skip(skip).to_list(limit)


async def find_one(coll: str, q: dict, sort: tuple | None = None) -> dict | None:
    return await get_db()[coll].find_one(_q(coll, q), sort=[sort] if sort else None)


async def get(coll: str, id: str | None) -> dict | None:
    return await find_one(coll, {"_id": id})


async def count(coll: str, q: dict | None = None) -> int:
    return await get_db()[coll].count_documents(_q(coll, q))


async def insert(coll: str, doc: dict) -> None:
    s = scope(coll)
    if coll not in GLOBAL and not s and not doc.get("tenant_id"):
        raise tenancy.NoTenantContext(f"platform insert into {coll} must name tenant_id")
    doc = {**doc, **s}
    if coll == "candidates":
        doc.setdefault("ref", ref_of(doc["_id"]))  # short per-tenant id the agent uses
    await get_db()[coll].insert_one(doc)


async def update(coll: str, q: dict, fields: dict) -> int:
    """$set `fields` on the first match; returns the number of matched docs (0 = not found)."""
    return (await get_db()[coll].update_one(_q(coll, q), {"$set": fields})).matched_count


async def update_many(coll: str, q: dict, fields: dict) -> int:
    return (await get_db()[coll].update_many(_q(coll, q), {"$set": fields})).matched_count


async def aggregate(coll: str, pipeline: list[dict]) -> list[dict]:
    """The tenant $match is always the first stage, so a pipeline can never read another tenant's rows."""
    cur = await get_db()[coll].aggregate([{"$match": scope(coll)}, *pipeline])
    return await cur.to_list(None)


async def find_one_and_update(coll: str, q: dict, fields: dict) -> dict | None:
    return await get_db()[coll].find_one_and_update(_q(coll, q), {"$set": fields})


async def distinct(coll: str, field: str, q: dict | None = None) -> list:
    return sorted(await get_db()[coll].distinct(field, _q(coll, q)))


async def delete(coll: str, q: dict) -> int:
    return (await get_db()[coll].delete_one(_q(coll, q))).deleted_count


# ---------- files (GridFS). The tenant is stamped into each file's metadata and re-checked on every read/delete ----------

def _file_oid(file_id: str | None) -> ObjectId | None:
    try:
        return ObjectId(file_id)
    except (InvalidId, TypeError):
        return None


async def put_file(name: str, content_type: str, data: bytes, kind: str, entity_id: str) -> str:
    meta = {"tenant_id": tenancy.require_tenant(), "content_type": content_type, "kind": kind, "entity_id": entity_id}
    return str(await AsyncGridFSBucket(get_db()).upload_from_stream(name, data, metadata=meta))


async def read_file(file_id: str | None) -> tuple[bytes, dict] | None:
    """(bytes, {name, content_type, kind, entity_id}) or None when it doesn't exist in THIS tenant (so other tenants' ids are just 'not found')."""
    oid, tid = _file_oid(file_id), tenancy.require_tenant()
    row = await get_db()["fs.files"].find_one({"_id": oid, "metadata.tenant_id": tid}) if oid else None
    if not row:
        return None
    out = await AsyncGridFSBucket(get_db()).open_download_stream(oid)
    return await out.read(), {"name": row["filename"], **{k: v for k, v in row["metadata"].items() if k != "tenant_id"}}


async def delete_file(file_id: str | None) -> None:
    oid, tid = _file_oid(file_id), tenancy.require_tenant()
    if oid and await get_db()["fs.files"].find_one({"_id": oid, "metadata.tenant_id": tid}):
        await AsyncGridFSBucket(get_db()).delete(oid)


# (collection, keys, options). Tenant-owned ones lead with tenant_id.
# Partial filters keep unmigrated legacy docs (no tenant_id/ref yet) from tripping the unique indexes.
INDEXES = [
    ("candidates", [("tenant_id", 1), ("status", 1)], {}),
    ("candidates", [("tenant_id", 1), ("ref", 1)], {"unique": True, "partialFilterExpression": {"ref": {"$exists": True}}}),
    ("candidates", [("tenant_id", 1), ("created_at", 1)], {}),
    ("hiring_managers", [("tenant_id", 1), ("email", 1)], {}),
    ("documents", [("tenant_id", 1), ("candidate_id", 1)], {}),
    ("interviews", [("tenant_id", 1), ("candidate_id", 1), ("starts_at", 1)], {}),
    ("interviews", [("tenant_id", 1), ("status", 1), ("starts_at", 1)], {}),
    ("onboarding", [("tenant_id", 1), ("candidate_id", 1)], {}),
    ("messages", [("tenant_id", 1), ("candidate_id", 1), ("created_at", 1)], {}),
    ("messages", [("tenant_id", 1), ("created_at", 1)], {}),
    ("activities", [("tenant_id", 1), ("candidate_id", 1), ("created_at", -1)], {}),
    ("activities", [("tenant_id", 1), ("actor_id", 1), ("created_at", -1)], {}),
    ("users", [("email", 1)], {"unique": True}),
    ("operators", [("email", 1)], {"unique": True}),
    ("operators", [("enroll_token_hash", 1)], {}),
    ("platform_audit", [("at", -1)], {}),
    # one Google/Microsoft identity can belong to only one user (field is optional: password-only users don't have it)
    ("users", [("identities.provider", 1), ("identities.sub", 1), ("identities.tid", 1)],
     {"unique": True, "partialFilterExpression": {"identities.provider": {"$exists": True}}}),
    ("memberships", [("tenant_id", 1), ("user_id", 1)], {"unique": True}),
    ("memberships", [("user_id", 1)], {}),
    ("memberships", [("invite_token_hash", 1)], {"unique": True, "partialFilterExpression": {"invite_token_hash": {"$type": "string"}}}),
    ("audit_log", [("tenant_id", 1), ("at", -1)], {}),
    # org structure: rows are ended (active=False), never deleted, so history survives restructuring
    ("teams", [("tenant_id", 1), ("status", 1)], {}),
    ("team_members", [("tenant_id", 1), ("team_id", 1), ("member_id", 1)], {"unique": True, "partialFilterExpression": {"active": True}}),
    ("team_members", [("tenant_id", 1), ("member_id", 1)], {}),
    ("reporting_lines", [("tenant_id", 1), ("member_id", 1), ("manager_id", 1)], {"unique": True, "partialFilterExpression": {"active": True}}),
    ("reporting_lines", [("tenant_id", 1), ("manager_id", 1)], {}),
    ("candidates", [("tenant_id", 1), ("owner_member_id", 1)], {}),
    ("jobs", [("tenant_id", 1), ("owner_member_id", 1)], {}),
    ("job_distributions", [("tenant_id", 1), ("job_id", 1)], {}),
    ("job_updates", [("tenant_id", 1), ("job_id", 1), ("at", -1)], {}),
    ("assignments", [("tenant_id", 1), ("entity_id", 1), ("at", -1)], {}),
    ("clients", [("tenant_id", 1), ("name", 1)], {}),
    ("tasks", [("tenant_id", 1), ("assignee_member_id", 1), ("status", 1), ("due_at", 1)], {}),
    ("candidates", [("tenant_id", 1), ("job_id", 1)], {}),
    ("candidates", [("tenant_id", 1), ("email", 1)], {}),
    # AI agent
    ("agent_actions", [("tenant_id", 1), ("status", 1), ("owner_member_id", 1)], {}),
    ("agent_actions", [("tenant_id", 1), ("idempotency_key", 1)], {"unique": True, "partialFilterExpression": {"idempotency_key": {"$type": "string"}}}),
    ("ai_events", [("tenant_id", 1), ("candidate_id", 1), ("at", -1)], {}),
    ("ai_events", [("tenant_id", 1), ("action_id", 1)], {}),
    ("mailboxes", [("tenant_id", 1), ("owner_member_id", 1)], {}),
    ("messages", [("tenant_id", 1), ("mailbox_id", 1), ("provider_msg_id", 1)], {"unique": True, "partialFilterExpression": {"provider_msg_id": {"$type": "string"}}}),
    ("messages", [("tenant_id", 1), ("awaiting_reply", 1), ("created_at", 1)], {}),
    ("notifications", [("tenant_id", 1), ("member_id", 1), ("at", -1)], {}),
    ("email_templates", [("tenant_id", 1), ("key", 1)], {"unique": True}),
]


async def ensure_indexes() -> None:
    for coll, keys, opts in INDEXES:
        await get_db()[coll].create_index(keys, **opts)
