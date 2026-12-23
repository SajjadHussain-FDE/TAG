"""Minimal jobs: a JD owned by one member, distributed to members/teams, with a client-update feed its viewers can read.
Visibility is access.job_filter(); only managers/admins (jobs.manage) whose scope contains the owner can change or distribute a job."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from . import access, ai, files, repo, tenancy, workflow
from .activity import audit
from .auth import get_principal, require_cap
from .db import new_id, now, ser
from .paging import PageParams, envelope

router = APIRouter(prefix="/api/jobs", dependencies=[Depends(get_principal)])
manage = Depends(require_cap("jobs.manage"))


class JobIn(BaseModel):
    title: str
    jd_text: str = ""
    client_id: str | None = None  # an existing client; its name is copied onto the job
    client_name: str = ""  # free text, only used when there is no client record
    client_contact_id: str | None = None  # an existing hiring_managers row (the client's contact)
    flow_id: str | None = None  # a saved flow; default = the client's default flow, else the company default


class JobPatch(BaseModel):
    title: str | None = None
    jd_text: str | None = None
    client_name: str | None = None
    client_id: str | None = None
    status: Literal["open", "on_hold", "closed"] | None = None
    flow_id: str | None = None  # "default" = company default
    remap: dict[str, str] = {}  # old stage key -> new stage key, for candidates whose stage isn't in the new flow


class DistributeIn(BaseModel):
    member_ids: list[str] = []
    team_ids: list[str] = []


class UpdateIn(BaseModel):
    text: str


async def _visible(jid: str) -> dict:
    j = await repo.find_one("jobs", {"_id": jid, **await access.job_filter()})
    if not j:
        raise HTTPException(404, "Job not found")
    return j


async def _managed(jid: str) -> dict:
    """A job the caller may change: visible AND owned inside their scope (distribution alone doesn't grant that)."""
    j = await _visible(jid)
    s = await access.scope()
    if not (s.everything or j["owner_member_id"] in s.members):
        raise HTTPException(404, "Job not found")
    return j


@router.post("", status_code=201, dependencies=[manage])
async def create_job(body: JobIn):
    if not body.title.strip():
        raise HTTPException(422, "A job needs a title")
    client = await repo.get("clients", body.client_id) if body.client_id else None
    if body.client_id and not client:
        raise HTTPException(422, "Unknown client")
    contact = await repo.get("hiring_managers", body.client_contact_id) if body.client_contact_id else None
    if body.client_contact_id and (not contact or (client and contact.get("client_id") != client["_id"])):
        raise HTTPException(422, "Unknown client contact")
    flow_id = await workflow.ref(body.flow_id or (client or {}).get("default_flow_id"))
    jid, owner = await new_id("j"), tenancy.current_member.get()[0]
    await repo.insert("jobs", {"_id": jid, **body.model_dump(), "flow_id": flow_id, "client_name": client["name"] if client else body.client_name,
                               "jd_file_id": None, "title": body.title.strip(), "status": "open", "owner_member_id": owner,
                               "created_by": tenancy.current_actor.get(), "created_at": now()})
    await access.record_assignment("job", jid, owner)
    if body.jd_text.strip():
        await ai.try_parse("jd", await repo.get("jobs", jid))
    return ser(await repo.get("jobs", jid))


async def by_stage(job_ids: list[str]) -> dict[str, dict[str, int]]:
    """Candidate counts per stage for these jobs, counting only candidates the caller may see."""
    rows = await repo.aggregate("candidates", [{"$match": {"job_id": {"$in": job_ids}, **await access.candidate_filter()}},
                                               {"$group": {"_id": {"j": "$job_id", "s": "$status"}, "n": {"$sum": 1}}}])
    out: dict[str, dict[str, int]] = {}
    for r in rows:
        out.setdefault(r["_id"]["j"], {})[r["_id"]["s"]] = r["n"]
    return out


@router.get("")
async def list_jobs(p: PageParams = Depends(), status: Literal["open", "on_hold", "closed"] | None = None):
    f = {**({"status": status} if status else {}), **await access.job_filter()}
    rows = [ser(j) for j in await repo.find("jobs", f, ("created_at", -1), p.limit, p.skip)]
    counts = await by_stage([r["id"] for r in rows])
    return envelope([{**r, "by_stage": counts.get(r["id"], {})} for r in rows], await repo.count("jobs", f), p)


@router.get("/{jid}")
async def job_detail(jid: str):
    j = await _visible(jid)
    q = {"job_id": jid}
    return {**ser(j), "by_stage": (await by_stage([jid])).get(jid, {}), "distributions": [ser(d) for d in await repo.find("job_distributions", {**q, "active": True})],
            "updates": [ser(u) for u in await repo.find("job_updates", q, ("at", -1), 100)]}


@router.patch("/{jid}", dependencies=[manage])
async def patch_job(jid: str, body: JobPatch):
    await _managed(jid)
    fields = body.model_dump(exclude_none=True)
    remap = fields.pop("remap", {})
    if fields.get("title") is not None and not fields["title"].strip():
        raise HTTPException(422, "A job needs a title")
    if "flow_id" in fields:
        fields["flow_id"] = await workflow.ref(fields["flow_id"])
        await _switch_flow(jid, fields["flow_id"], remap)
    if "client_id" in fields:
        client = await repo.get("clients", fields["client_id"])
        if not client:
            raise HTTPException(422, "Unknown client")
        fields["client_name"] = client["name"]
    if fields:
        await repo.update("jobs", {"_id": jid}, fields)
        await audit("job.update", "job", jid, {k: v for k, v in fields.items() if k != "jd_text"})
    return {"ok": True}


async def _switch_flow(jid: str, flow_id: str | None, remap: dict[str, str]) -> None:
    """Moving a job to another flow: candidates on a stage the new flow lacks must be mapped to one it has, or the switch is refused (409 lists them)."""
    keys = await workflow.keys(flow_id)
    stale = {k: n for k, n in await by_stage_all(jid) if k not in keys}
    missing = {k: n for k, n in stale.items() if remap.get(k) not in keys}
    if missing:
        raise HTTPException(409, {"code": "remap", "stale": missing, "message": "Some candidates are on stages the new flow doesn't have. Map them to a stage of the new flow."})
    for c in await repo.find("candidates", {"job_id": jid, "status": {"$in": list(stale)}}):
        await workflow.move_stage(c, remap[c["status"]])


async def by_stage_all(jid: str) -> list[tuple[str, int]]:
    """(stage key, count) over ALL the job's candidates, whoever may see them: a flow switch must not strand anyone."""
    rows = await repo.aggregate("candidates", [{"$match": {"job_id": jid}}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])
    return [(r["_id"], r["n"]) for r in rows]


@router.post("/{jid}/distribute", dependencies=[manage])
async def distribute(jid: str, body: DistributeIn):
    """Targets must be in the caller's scope: members they manage, teams they belong to or lead (admins: anyone)."""
    await _managed(jid)
    s = await access.scope()
    targets = []
    for mid in body.member_ids:
        if not await access.assignee(mid):
            raise HTTPException(404, "Member not found")
        targets.append({"member_id": mid})
    for tid in body.team_ids:
        t = await repo.get("teams", tid)
        if not t or t["status"] != "active" or not (s.everything or tid in s.my_teams):
            raise HTTPException(404, "Team not found")
        targets.append({"team_id": tid})
    for t in targets:
        if not await repo.find_one("job_distributions", {"job_id": jid, "active": True, **t}):
            await repo.insert("job_distributions", {"_id": await new_id("jd"), "job_id": jid, "member_id": None, "team_id": None, **t,
                                                    "active": True, "distributed_by": tenancy.current_actor.get(), "at": now(), "ended_at": None})
    await audit("job.distribute", "job", jid, body.model_dump())
    return {"distributed": len(targets)}


@router.post("/{jid}/updates", status_code=201, dependencies=[manage])
async def post_update(jid: str, body: UpdateIn):
    await _managed(jid)
    if not body.text.strip():
        raise HTTPException(422, "An update needs text")
    uid = await new_id("ju")
    await repo.insert("job_updates", {"_id": uid, "job_id": jid, "text": body.text.strip(), "posted_by": tenancy.current_actor.get(), "at": now()})
    return {"id": uid}


@router.put("/{jid}/jd-file", dependencies=[manage])
async def upload_jd(jid: str, request: Request, filename: str):
    j = await _managed(jid)
    fid = await files.store(request, filename, "jd", jid)
    await repo.delete_file(j.get("jd_file_id"))
    await repo.update("jobs", {"_id": jid}, {"jd_file_id": fid})
    await audit("job.jd_upload", "job", jid, {"filename": filename})
    await ai.try_parse("jd", {**j, "jd_file_id": fid})
    return {"ok": True}


@router.get("/{jid}/jd-file")
async def download_jd(jid: str):
    return await files.download((await _visible(jid)).get("jd_file_id"))  # exactly as visible as the job itself
