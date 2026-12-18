from datetime import datetime, timezone

from pymongo import AsyncMongoClient

from . import tenancy
from .config import settings

_client: AsyncMongoClient | None = None


def get_db():
    global _client
    if _client is None:
        _client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
    return _client[settings.mongodb_db]


def now() -> datetime:
    return datetime.now(timezone.utc)


async def _next(key: str) -> int:
    doc = await get_db().counters.find_one_and_update({"_id": key}, {"$inc": {"n": 1}}, upsert=True, return_document=True)
    return doc["n"]


async def new_id(prefix: str) -> str:
    """Tenant-owned doc id: "<tenant>-<prefix><n>", e.g. t1-c4. The counter is per tenant, so refs ("c4") restart per tenant
    while the id stays globally unique. The short ref (ref_of) is what the small LLM sees, since it garbles ObjectIds."""
    tid = tenancy.require_tenant()
    return f"{tid}-{prefix}{await _next(f'{tid}:{prefix}')}"


async def new_global_id(prefix: str) -> str:
    """Id for global (non tenant-owned) docs: tenants (t1), users (u1)."""
    return f"{prefix}{await _next(prefix)}"


def ref_of(doc_id: str) -> str:
    """"t1-c4" -> "c4". Legacy un-prefixed ids ("c4") are their own ref."""
    return doc_id.split("-", 1)[-1]


def ser(doc: dict | None) -> dict | None:
    """Mongo doc -> JSON-friendly dict (`_id` -> `id`, datetimes -> ISO strings)."""
    if doc is None:
        return None
    out = {}
    for k, v in doc.items():
        if k == "tenant_id":
            continue  # internal; clients never need it and must not be able to depend on it
        if k == "_id":
            out["id"] = v
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out
