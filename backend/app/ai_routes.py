"""HTTP surface for the AI agent: the approvals inbox, audit trail, rules, templates, notifications and per-candidate/job AI actions.
Visibility follows access.py throughout (an action is visible to its owner, its creator and anyone whose scope contains the owner)."""
import logging
from typing import Literal

import openai
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import access, actions, ai, repo, tenancy
from .actions import AUTO_OK, DEFAULT_SETTINGS
from .agent.graph import AgentNotConfigured
from .auth import Principal, get_principal, require_cap
from .db import now, ser
from .paging import PageParams, envelope

log = logging.getLogger("tag.ai")
router = APIRouter(prefix="/api", dependencies=[Depends(get_principal)])


async def _llm(coro):
    try:
        return await coro
    except AgentNotConfigured as e:
        raise HTTPException(503, str(e))
    except HTTPException:
        raise
    except Exception as e:  # provider failure: say what to do, never echo the provider's text (it can carry request details)
        log.exception("AI call failed")
        if isinstance(e, openai.AuthenticationError):
            raise HTTPException(502, "The AI provider rejected OPENROUTER_API_KEY. Check the key in backend/.env and restart the backend.")
        raise HTTPException(502, f"The AI model call failed ({type(e).__name__}); see the server log.")


async def _cand(cid: str) -> dict:
    c = await access.candidate(cid)
    if not c:
        raise HTTPException(404, "Candidate not found")
    return c


# ---------- approvals ----------

@router.get("/ai/actions")
async def list_actions(p: PageParams = Depends(), status: Literal["pending", "executed", "failed", "rejected", "executing", "all"] = "pending", candidate_id: str | None = None):
    f = {**await actions.action_filter(), **({} if status == "all" else {"status": status}), **({"candidate_id": candidate_id} if candidate_id else {})}
    rows = [ser(a) | {"summary": actions.preview(a)} for a in await repo.find("agent_actions", f, ("created_at", -1), p.limit, p.skip)]
    names = {c["_id"]: c["name"] for c in await repo.find("candidates", {"_id": {"$in": [r["candidate_id"] for r in rows if r["candidate_id"]]}})}
    return envelope([{**r, "candidate_name": names.get(r["candidate_id"])} for r in rows], await repo.count("agent_actions", f), p)


class EditIn(BaseModel):
    subject: str | None = None
    body: str | None = None


@router.post("/ai/actions/{aid}/approve")
async def approve(aid: str, body: EditIn | None = None):
    return ser(await actions.approve(aid, body.model_dump(exclude_none=True) if body else None))


class RejectIn(BaseModel):
    reason: str = ""


@router.post("/ai/actions/{aid}/reject")
async def reject(aid: str, body: RejectIn | None = None):
    await actions.reject(aid, body.reason if body else "")
    return {"ok": True}


@router.get("/ai/events")
async def events(p: PageParams = Depends(), candidate_id: str | None = None, action_id: str | None = None):
    """The AI history. Limited to candidates the caller may see (events not tied to a candidate are hidden unless you can see everything)."""
    ids = await access.visible_candidate_ids()
    f = {**({"candidate_id": candidate_id} if candidate_id else {}), **({"action_id": action_id} if action_id else {})}
    if ids is not None:
        f["candidate_id"] = {"$in": ids} if not candidate_id else (candidate_id if candidate_id in ids else "")
    rows = [ser(e) for e in await repo.find("ai_events", f, ("at", -1), p.limit, p.skip)]
    return envelope(rows, await repo.count("ai_events", f), p)


# ---------- automation rules and templates ----------

class SettingsIn(BaseModel):
    auto: list[str] | None = None
    followup_after_hours: int | None = None
    max_followups: int | None = None
    daily_auto_cap: int | None = None


@router.get("/ai/settings")
async def get_settings():
    return {**await actions.settings(), "auto_allowed_kinds": sorted(AUTO_OK)}


@router.put("/ai/settings", dependencies=[Depends(require_cap("automation.manage"))])
async def put_settings(body: SettingsIn):
    f = body.model_dump(exclude_none=True)
    if set(f.get("auto", [])) - AUTO_OK:
        raise HTTPException(422, f"Only these may run without approval: {', '.join(sorted(AUTO_OK))}")
    if any(v < 0 for k, v in f.items() if k != "auto"):
        raise HTTPException(422, "Numbers must not be negative")
    sid = f"{tenancy.require_tenant()}-ai"
    if await repo.get("ai_settings", sid):
        await repo.update("ai_settings", {"_id": sid}, f)
    else:
        await repo.insert("ai_settings", {"_id": sid, **f})
    await actions.event("settings_changed", "user", detail=f)
    return await actions.settings()


class TemplateIn(BaseModel):
    subject: str
    body: str


@router.get("/ai/templates")
async def templates():
    custom = {t["key"]: t for t in await repo.find("email_templates")}
    return [{"key": k, "subject": (custom.get(k) or t)["subject"], "body": (custom.get(k) or t)["body"], "custom": k in custom} for k, t in actions.TEMPLATES.items()]


@router.put("/ai/templates/{key}", dependencies=[Depends(require_cap("templates.manage"))])
async def put_template(key: str, body: TemplateIn):
    """Saving a template is what approves it: only holders of templates.manage can, and rules only ever send templates."""
    if key not in actions.TEMPLATES:
        raise HTTPException(404, "Unknown template")
    if await repo.find_one("email_templates", {"key": key}):
        await repo.update("email_templates", {"key": key}, body.model_dump())
    else:
        await repo.insert("email_templates", {"_id": f"{tenancy.require_tenant()}-tpl-{key}", "key": key, **body.model_dump()})
    await actions.event("template_changed", "user", detail={"key": key})
    return {"ok": True}


# ---------- notifications ----------

@router.get("/notifications")
async def notifications(p: PageParams = Depends(), pr: Principal = Depends(get_principal)):
    f = {"member_id": pr.membership_id}
    rows = [ser(n) for n in await repo.find("notifications", f, ("at", -1), p.limit, p.skip)]
    return {**envelope(rows, await repo.count("notifications", f), p), "unread": await repo.count("notifications", {**f, "read": False})}


@router.post("/notifications/read")
async def read_all(pr: Principal = Depends(get_principal)):
    await repo.update_many("notifications", {"member_id": pr.membership_id, "read": False}, {"read": True})
    return {"ok": True}


# ---------- per-candidate / per-job AI ----------

@router.post("/candidates/{cid}/parse-resume")
async def parse_resume(cid: str):
    return await _llm(ai.parse_resume(await _cand(cid)))


@router.post("/candidates/{cid}/analyze")
async def analyze(cid: str):
    return ser(await _llm(ai.analyze(await _cand(cid))))


class OutreachIn(BaseModel):
    template: Literal["outreach", "followup", "update"] = "outreach"
    note: str = ""


@router.post("/candidates/{cid}/outreach", status_code=201)
async def outreach(cid: str, body: OutreachIn):
    """Queue a templated email to the candidate (it still needs approval unless a rule allows it to run)."""
    return ser(await ai.draft_email(await _cand(cid), body.template, body.note))


class FeedbackIn(BaseModel):
    text: str
    decision: Literal["approved", "rejected", "hold"] | None = None


@router.post("/candidates/{cid}/client-feedback", status_code=201)
async def client_feedback(cid: str, body: FeedbackIn):
    c = await _cand(cid)
    if not body.text.strip():
        raise HTTPException(422, "Feedback needs text")
    return {"proposed": [ser(a) for a in await ai.record_feedback(c, body.text.strip(), body.decision)]}


@router.post("/jobs/{jid}/parse")
async def parse_job(jid: str):
    j = await repo.find_one("jobs", {"_id": jid, **await access.job_filter()})
    if not j:
        raise HTTPException(404, "Job not found")
    return await _llm(ai.parse_jd(j))
