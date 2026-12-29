"""Who did what: tenant-level `audit_log` entries, stamped with the acting user."""
from . import repo, tenancy
from .db import new_id, now


async def audit(action: str, target_type: str, target_id: str, meta: dict | None = None) -> None:
    await repo.insert(
        "audit_log",
        {"_id": await new_id("au"), "actor_id": tenancy.current_actor.get(), "action": action, "target_type": target_type,
         "target_id": target_id, "meta": meta or {}, "at": now()},
    )


async def worked_on(jd_ref: str) -> None:
    """Show on the job who last changed something for it, and keep everyone who ever has. Call after a person's write."""
    uid = tenancy.current_actor.get()
    user = await repo.get("users", uid)
    name = user.get("name") or user["email"]
    await repo.update("jds", {"ref": jd_ref}, {"lastWorked": {"id": uid, "name": name, "at": now()}, f"workedBy.{uid}": name})
