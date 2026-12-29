"""Who may see what. Everyone has their own workspace (the JDs they own, with those JDs' resumes); a Manager may also
open and work on a teammate's. Every JD or resume a request names is looked up here."""
from fastapi import HTTPException

from . import repo, tenancy
from .permissions import MANAGERS


def is_manager() -> bool:
    member = tenancy.current_member.get()
    return bool(member) and member[1] in MANAGERS


def _mine(doc: dict) -> bool:
    return is_manager() or doc.get("ownerId") == tenancy.current_actor.get()


def own_filter() -> dict:
    """What a list shows: your own, for Managers too. The team view is where they see everyone's."""
    return {"ownerId": tenancy.current_actor.get()}


async def jd(ref: str) -> dict:
    j = await repo.find_one("jds", {"ref": ref})
    if not j or not _mine(j):
        raise HTTPException(404, "Job description not found")
    return j


async def resume(ref: str) -> dict:
    r = await repo.find_one("resumes", {"ref": ref})
    if r:
        # once its JD is deleted a resume stays with whoever deleted it
        j = r if r.get("jdDeleted") else await repo.find_one("jds", {"ref": r["jd"]})
        if j and _mine(j):
            return r
    raise HTTPException(404, "Resume not found")


async def own_resumes() -> dict:
    refs = await repo.distinct("jds", "ref", own_filter())
    return {"$or": [{"jd": {"$in": refs}, "jdDeleted": {"$ne": True}}, {"jdDeleted": True, **own_filter()}]}
