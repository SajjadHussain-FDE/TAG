from datetime import datetime, timezone

from pymongo import AsyncMongoClient

from .config import settings

_client: AsyncMongoClient | None = None


def get_db():
    global _client
    if _client is None:
        _client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
    return _client[settings.mongodb_db]


def now() -> datetime:
    return datetime.now(timezone.utc)


async def new_id(prefix: str) -> str:
    """Short readable ids (c1, i3, ...) so a small LLM can't garble them like ObjectIds."""
    doc = await get_db().counters.find_one_and_update(
        {"_id": prefix}, {"$inc": {"n": 1}}, upsert=True, return_document=True
    )
    return f"{prefix}{doc['n']}"


def ser(doc: dict | None) -> dict | None:
    """Mongo doc -> JSON-friendly dict (`_id` -> `id`, datetimes -> ISO strings)."""
    if doc is None:
        return None
    out = {}
    for k, v in doc.items():
        if k == "_id":
            out["id"] = v
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out
