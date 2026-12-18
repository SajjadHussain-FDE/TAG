"""All collection access goes through here, so tenant scoping has exactly one seam: scope().

Nothing outside db.py / repo.py should call get_db().<collection> directly.
"""
from .db import get_db


def scope() -> dict:
    # shortcut: single-tenant, no filter. Return {"tenant_id": <current tenant>} here when tenancy lands;
    # it is merged into every query and every insert below.
    return {}


def _q(q: dict | None) -> dict:
    return {**(q or {}), **scope()}


async def find(coll: str, q: dict | None = None, sort=("_id", 1), limit: int | None = None) -> list[dict]:
    return await get_db()[coll].find(_q(q)).sort(*sort).to_list(limit)


async def find_one(coll: str, q: dict, sort: tuple | None = None) -> dict | None:
    return await get_db()[coll].find_one(_q(q), sort=[sort] if sort else None)


async def get(coll: str, id: str | None) -> dict | None:
    return await find_one(coll, {"_id": id})


async def count(coll: str, q: dict | None = None) -> int:
    return await get_db()[coll].count_documents(_q(q))


async def insert(coll: str, doc: dict) -> None:
    await get_db()[coll].insert_one({**doc, **scope()})


async def update(coll: str, q: dict, fields: dict) -> int:
    """$set `fields` on the first match; returns the number of matched docs (0 = not found)."""
    return (await get_db()[coll].update_one(_q(q), {"$set": fields})).matched_count


async def find_one_and_update(coll: str, q: dict, fields: dict) -> dict | None:
    return await get_db()[coll].find_one_and_update(_q(q), {"$set": fields})


# Prefix each with tenant_id when tenancy lands.
INDEXES = [
    ("candidates", [("status", 1)]),
    ("documents", [("candidate_id", 1)]),
    ("interviews", [("candidate_id", 1), ("starts_at", 1)]),
    ("interviews", [("status", 1), ("starts_at", 1)]),
    ("onboarding", [("candidate_id", 1)]),
    ("messages", [("candidate_id", 1), ("created_at", 1)]),
    ("activities", [("candidate_id", 1), ("created_at", -1)]),
]


async def ensure_indexes() -> None:
    for coll, keys in INDEXES:
        await get_db()[coll].create_index(keys)
