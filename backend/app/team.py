"""The Manager's view over everyone's workspace: who holds which JDs, how far each one is and who last worked on it."""
from fastapi import APIRouter, Depends

from . import jds, matching, repo
from .auth import require_role
from .permissions import MANAGERS

router = APIRouter(prefix="/api/team", dependencies=[Depends(require_role(*MANAGERS))])


@router.get("")
async def overview():
    """shortcut: every JD of the company in one answer. Page it when a team gets hundreds."""
    memberships = await repo.find("memberships")
    users = {u["_id"]: u for u in await repo.find("users", {"_id": {"$in": [m["user_id"] for m in memberships]}})}
    rows = await repo.find("jds", sort=("updatedAt", -1))
    found = await matching.counts([j["ref"] for j in rows])
    held: dict = {}
    for j in rows:
        out = jds._out(j, found.get(j["ref"]))
        del out["jdText"]
        held.setdefault(j.get("ownerId"), []).append(out)
    members = []
    for m in memberships:
        u, mine = users[m["user_id"]], held.pop(m["user_id"], [])
        if m["status"] == "active" or mine:
            members.append({"id": u["_id"], "name": u.get("name") or u["email"], "active": m["status"] == "active", "jds": mine})
    # no owner, or the owner has left the team
    return {"members": sorted(members, key=lambda m: m["name"].casefold()), "unassigned": [j for left in held.values() for j in left]}
