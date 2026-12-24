"""Who did what: tenant-level `audit_log` entries, stamped with the acting user."""
from . import repo, tenancy
from .db import new_id, now


async def audit(action: str, target_type: str, target_id: str, meta: dict | None = None) -> None:
    await repo.insert(
        "audit_log",
        {"_id": await new_id("au"), "actor_id": tenancy.current_actor.get(), "action": action, "target_type": target_type,
         "target_id": target_id, "meta": meta or {}, "at": now()},
    )
