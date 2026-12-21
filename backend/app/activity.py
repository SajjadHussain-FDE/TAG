"""Who did what. Candidate timeline entries (`activities`) and tenant-level `audit_log` entries, both stamped with the acting user."""
from . import repo, tenancy
from .db import new_id, now


async def log_activity(candidate_id: str, text: str, kind: str = "note", meta: dict | None = None) -> None:
    """kind: stage | feedback | assign | interview | task | note. `meta` carries machine-readable detail (e.g. {from, to})."""
    await repo.insert(
        "activities",
        {"_id": await new_id("a"), "candidate_id": candidate_id, "text": text, "type": kind, "meta": meta or {},
         "actor_id": tenancy.current_actor.get(), "created_at": now()},
    )


async def audit(action: str, target_type: str, target_id: str, meta: dict | None = None) -> None:
    await repo.insert(
        "audit_log",
        {"_id": await new_id("au"), "actor_id": tenancy.current_actor.get(), "action": action, "target_type": target_type,
         "target_id": target_id, "meta": meta or {}, "at": now()},
    )
