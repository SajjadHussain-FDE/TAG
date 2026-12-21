"""Who may see/act on what, inside the caller's tenant. The structure (teams, reporting lines) decides it, computed fresh from the
CURRENT rows on every use; ownership (`owner_member_id`) is stored on the work itself, so restructuring never rewrites history.

Scope = the member ids whose work the caller may see: themselves, and (only for roles with `scope.reports`) their transitive
reports plus the members of teams they lead. Admins, and tenants whose visibility_policy is "open", see everything.
Fails closed: with no member in context (see repo.tenant_context) every function here raises like a missing tenant.
"""
from dataclasses import dataclass

from . import repo, tenancy
from .activity import log_activity
from .db import new_id, now
from .permissions import can


@dataclass(frozen=True)
class Scope:
    everything: bool
    members: frozenset = frozenset()   # membership ids in scope (always includes the caller)
    my_teams: frozenset = frozenset()  # live teams the caller belongs to or leads


def _me() -> tuple[str, str]:
    m = tenancy.current_member.get()
    if not m:
        raise tenancy.NoTenantContext("no member in context")
    return m


async def policy() -> str:
    s = await repo.get("org_settings", f"{tenancy.require_tenant()}-settings")
    return (s or {}).get("visibility_policy", "scoped")


async def scope() -> Scope:
    # shortcut: recomputed on each call (a few small queries); cache per request if a tenant ever makes this hot
    mid, role = _me()
    if role == "tenant_admin" or await policy() == "open":
        return Scope(True)
    members = {mid}
    live = {t["_id"] for t in await repo.find("teams", {"status": "active"})}
    mine = [t for t in await repo.find("team_members", {"member_id": mid, "active": True}) if t["team_id"] in live]
    if can(role, "scope.reports"):
        led = [t["team_id"] for t in mine if t["team_role"] == "lead"]
        if led:
            members |= {t["member_id"] for t in await repo.find("team_members", {"team_id": {"$in": led}, "active": True})}
        under: dict[str, list[str]] = {}
        for r in await repo.find("reporting_lines", {"active": True}):
            under.setdefault(r["manager_id"], []).append(r["member_id"])
        todo = list(members)
        while todo:  # BFS; `members` doubles as the visited set, so a (forbidden) cycle can't loop
            for x in under.get(todo.pop(), []):
                if x not in members:
                    members.add(x)
                    todo.append(x)
    active = {m["_id"] for m in await repo.find("memberships", {"status": "active"})}
    return Scope(False, frozenset(members & active | {mid}), frozenset(t["team_id"] for t in mine))


async def candidate_filter() -> dict:
    """Mongo fragment for `candidates`: own/in-scope owners, plus the unassigned pool for those who may assign. {} = no restriction."""
    s = await scope()
    if s.everything:
        return {}
    ors = [{"owner_member_id": {"$in": sorted(s.members)}}]
    if can(_me()[1], "candidates.assign"):
        ors.append({"owner_member_id": None})  # matches missing too, so pre-existing candidates count as unassigned
    if can(_me()[1], "jobs.manage"):  # managers also run every candidate on a job they own, whoever sourced it
        mine = [j["_id"] for j in await repo.find("jobs", {"owner_member_id": {"$in": sorted(s.members)}})]
        if mine:
            ors.append({"job_id": {"$in": mine}})
    return {"$or": ors}


async def candidate(cid: str | None) -> dict | None:
    """The candidate only if the caller may see it (None otherwise, so routes answer 404)."""
    return await repo.find_one("candidates", {"_id": cid, **await candidate_filter()})


async def visible_candidate_ids() -> list[str] | None:
    """For child collections (messages, interviews...). None = no restriction."""
    f = await candidate_filter()
    return None if not f else [c["_id"] for c in await repo.find("candidates", f)]  # shortcut: loads whole docs; add a projection if tenants get large


async def job_filter() -> dict:
    """Jobs I own or that are in scope, or that were distributed to me, my scope or one of my teams."""
    s = await scope()
    if s.everything:
        return {}
    mem, teams = sorted(s.members), sorted(s.my_teams)
    dist = await repo.find("job_distributions", {"active": True, "$or": [{"member_id": {"$in": mem}}, {"team_id": {"$in": teams}}]})
    return {"$or": [{"owner_member_id": {"$in": mem}}, {"_id": {"$in": [d["job_id"] for d in dist]}}]}


async def assignee(member_id: str | None) -> dict | None:
    """An active member the caller may hand work to (in their scope). Managers can't push work out of, or pull it into, their tree."""
    if not member_id:
        return None
    m = await repo.find_one("memberships", {"_id": member_id, "status": "active"})
    s = await scope()
    return m if m and (s.everything or member_id in s.members) else None


async def record_assignment(kind: str, entity_id: str, member_id: str | None) -> None:
    m = await repo.get("memberships", member_id) if member_id else None
    u = await repo.get("users", m["user_id"]) if m else None
    await repo.insert("assignments", {  # user ids are stored too, so the history stays readable after a membership is hard-removed
        "_id": await new_id("as"), "entity_type": kind, "entity_id": entity_id, "assignee_member_id": member_id,
        "assignee_user_id": m["user_id"] if m else None, "assigned_by_user_id": tenancy.current_actor.get(), "at": now(),
    })
    if kind == "candidate":
        await log_activity(entity_id, f"Assigned to {u['name']}" if u else "Moved to the unassigned pool", "assign", {"to": member_id})

