"""Agent tools. Anything outward-facing or status-changing is PROPOSED through actions.submit (human approval by default); only internal
bookkeeping (documents, onboarding) is written directly. There is deliberately no tool that approves an action.

Errors are returned as strings (not raised) so the model can read them and recover. Tenant/permission errors still raise (fail closed).
"""
import re
from datetime import datetime

from langchain_core.tools import tool

from fastapi import HTTPException

from .. import access, actions, ai, repo, workflow
from ..activity import log_activity
from ..db import new_id, now, ref_of


# ---------- helpers ----------

async def find_candidate(ref: str) -> dict | None:
    """Resolve a candidate by id ("c1") or by (partial) name."""
    ref = (ref or "").strip()
    if not ref:
        return None
    flt = await access.candidate_filter()  # the agent acts as the logged-in user: it only ever sees what they may see
    c = await repo.find_one("candidates", {"ref": ref, **flt})  # the agent only ever knows the short per-tenant ref
    if c:
        return c
    matches = await repo.find("candidates", {"name": {"$regex": re.escape(ref), "$options": "i"}, **flt}, limit=5)
    return matches[0] if len(matches) == 1 else None


_log = log_activity


def _outcome(a: dict | None, what: str) -> str:
    """Tools never act on their own: they propose, and say so. A tenant rule may let a templated email run straight away."""
    if not a:
        return "Already proposed earlier."
    if a["status"] == "executed":
        return f"Done: {what}."
    if a["status"] == "failed":
        return f"Error: could not do it ({a['error']})."
    return f"Queued for approval as {ref_of(a['_id'])} ({what}). Nothing has been sent or changed yet; tell the user it needs their approval."


def _valid_iso(s: str) -> str | None:
    """Normalise to wall-clock 'YYYY-MM-DDTHH:MM'; None if unparseable."""
    try:
        return datetime.fromisoformat(s.strip().replace("Z", "")).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def _nf(ref: str) -> str:
    return f"Error: no unique candidate matches '{ref}'. Use list_candidates to find the id."


async def _blocked(c: dict, tool: str) -> str | None:
    """The candidate's current stage may restrict which outward tools the agent uses there (empty list = no restriction)."""
    cur = (await workflow.playbook(c))["current"] or {}
    allowed = cur.get("actions") or []
    if allowed and tool not in allowed:
        return (f"Error: '{tool}' is not allowed in stage '{c['status']}' of this flow (allowed: {', '.join(allowed)}). "
                "Do something permitted, or tell the recruiter what you would have done.")
    return None


# ---------- tools ----------

async def _guard(coro) -> str:
    from .graph import AgentNotConfigured
    try:
        return await coro
    except (HTTPException, AgentNotConfigured) as e:
        return f"Error: {getattr(e, 'detail', e)}"


@tool
async def list_candidates() -> str:
    """List all candidates with id, name, role, status."""
    rows = await repo.find("candidates", await access.candidate_filter(), limit=200)
    return "\n".join(f"{c['ref']}: {c['name']} - {c['role']} [{c['status']}]" for c in rows) or "none"


@tool
async def get_candidate(candidate: str) -> str:
    """Full picture of one candidate: status, documents, interviews, onboarding, recent messages, AI analysis.
    `candidate` is an id like "c1" or a name."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    q = {"candidate_id": c["_id"]}
    docs = await repo.find("documents", q, limit=50)
    ivs = await repo.find("interviews", q, limit=50)
    ob = await repo.find("onboarding", q, limit=50)
    msgs = await repo.find("messages", q, ("created_at", -1), 5)
    lines = [f"{c['ref']}: {c['name']} <{c['email']}> - {c['role']} [{c['status']}]"]
    lines.append("Documents: " + (", ".join(f"{d['name']}={'received' if d['received'] else 'MISSING'}" for d in docs) or "none"))
    lines.append("Interviews: " + (", ".join(f"{i['starts_at']} ({i['status']})" for i in ivs) or "none"))
    lines.append("Onboarding: " + (", ".join(f"{o['title']}={'done' if o['done'] else 'todo'}" for o in ob) or "none"))
    lines.append("Recent messages: " + (" | ".join(f"{m['direction']}: {m['subject']}" for m in msgs) or "none"))
    if c.get("analysis"):
        lines.append(f"AI analysis: {c['analysis']['score']}/100 {c['analysis']['recommendation']}")
    return "\n".join(lines)


@tool
async def send_email(candidate: str, subject: str, body: str) -> str:
    """Propose a free-form email to a candidate (always needs the recruiter's approval). `candidate` is an id like "c1" or a name."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if err := await _blocked(c, "send_email"):
        return err
    return _outcome(await actions.submit("email.reply", c, {"to": c["email"], "subject": subject, "body": body}), f"email to {c['name']}: {subject}")


@tool
async def draft_outreach(candidate: str, template: str = "outreach", note: str = "") -> str:
    """Queue an email to a candidate from an approved template. `template` is one of outreach, followup, update; `note` fills the template's {{note}} (e.g. a line about the role)."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if template not in ("outreach", "followup", "update"):
        return "Error: template must be outreach, followup or update."
    if err := await _blocked(c, "draft_outreach"):
        return err
    return _outcome(await ai.draft_email(c, template, note), f"{template} email to {c['name']}")


@tool
async def analyze_candidate(candidate: str) -> str:
    """Score how well a candidate fits their job from the resume and JD (advisory, changes nothing)."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)

    async def go():
        f = await ai.analyze(c)
        return f"{c['name']}: {f['score']}/100, {f['recommendation']}. Strengths: {', '.join(f['strengths']) or 'none'}. Gaps: {', '.join(f['gaps']) or 'none'}."
    return await _guard(go())


@tool
async def record_client_feedback(candidate: str, text: str, decision: str = "") -> str:
    """Record what the client said about a candidate. `decision` is approved, rejected, hold or empty. Queues a candidate update and stage move for approval."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    out = await ai.record_feedback(c, text, decision if decision in ("approved", "rejected", "hold") else None, "agent")
    return f"Feedback recorded; {len(out)} follow-up action(s) queued for approval."


@tool
async def list_pending_actions() -> str:
    """List actions waiting for a human to approve."""
    rows = await repo.find("agent_actions", {"status": "pending", **await actions.action_filter()}, ("created_at", 1), 30)
    return "\n".join(f"{ref_of(a['_id'])}: {actions.preview(a)}" for a in rows) or "none"


@tool
async def schedule_interview(candidate: str, starts_at: str, duration_min: int = 45) -> str:
    """Propose an interview. `starts_at` is local wall-clock ISO like 2026-12-22T14:00. On approval it emails the candidate, creates the interview and moves the stage to 'interview'."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if err := await _blocked(c, "schedule_interview"):
        return err
    when = _valid_iso(starts_at)
    if not when:
        return f"Error: '{starts_at}' is not a valid ISO datetime (use YYYY-MM-DDTHH:MM)."
    subject = f"Interview invitation - {c['role']}"
    body = (f"Hi {c['name'].split()[0]},\n\nWe'd like to invite you to an interview on {when.replace('T', ' at ')} ({duration_min} min). "
            "Please confirm if this works for you.\n\nBest,\nTAG Recruiting")
    return _outcome(await actions.submit("interview.schedule", c, {"to": c["email"], "subject": subject, "body": body, "starts_at": when, "duration_min": duration_min}), f"interview with {c['name']} at {when}")


@tool
async def reschedule_interview(candidate: str, new_starts_at: str, reason: str = "") -> str:
    """Propose moving the candidate's active (scheduled/rescheduled) interview. `new_starts_at` is local wall-clock ISO like 2026-12-23T11:00."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if err := await _blocked(c, "reschedule_interview"):
        return err
    when = _valid_iso(new_starts_at)
    if not when:
        return f"Error: '{new_starts_at}' is not a valid ISO datetime (use YYYY-MM-DDTHH:MM)."
    iv = await repo.find_one("interviews", {"candidate_id": c["_id"], "status": {"$in": ["scheduled", "rescheduled"]}}, ("starts_at", -1))
    if not iv:
        return f"Error: {c['name']} has no active interview. Use schedule_interview instead."
    body = (f"Hi {c['name'].split()[0]},\n\nYour interview has been moved from {iv['starts_at'].replace('T', ' ')} to {when.replace('T', ' ')}."
            + (f" Reason: {reason}." if reason else "") + "\n\nBest,\nTAG Recruiting")
    return _outcome(await actions.submit("interview.reschedule", c, {"to": c["email"], "subject": f"Interview rescheduled - {c['role']}", "body": body,
                                                                     "starts_at": when, "interview_id": iv["_id"], "reason": reason}), f"move {c['name']}'s interview to {when}")


@tool
async def request_documents(candidate: str, doc_names: list[str]) -> str:
    """Add the documents to the candidate's checklist and propose an email asking for them."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if not doc_names:
        return "Error: doc_names is empty."
    if err := await _blocked(c, "request_documents"):
        return err
    for name in doc_names:
        existing = await repo.find_one("documents", {"candidate_id": c["_id"], "name": {"$regex": f"^{re.escape(name)}$", "$options": "i"}})
        if existing:
            await repo.update("documents", {"_id": existing["_id"]}, {"last_requested_at": now()})
        else:
            await repo.insert("documents", {"_id": await new_id("d"), "candidate_id": c["_id"], "name": name, "received": False, "last_requested_at": now()})
    listing = "\n".join(f"- {n}" for n in doc_names)
    body = f"Hi {c['name'].split()[0]},\n\nCould you please send the following at your earliest convenience?\n{listing}\n\nThanks,\nTAG Recruiting"
    return _outcome(await actions.submit("email.reply", c, {"to": c["email"], "subject": "Documents needed to move forward", "body": body}), f"ask {c['name']} for {', '.join(doc_names)}")


@tool
async def mark_document_received(candidate: str, doc_name: str) -> str:
    """Mark a candidate's document as received."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    d = await repo.find_one_and_update("documents", {"candidate_id": c["_id"], "name": {"$regex": re.escape(doc_name), "$options": "i"}}, {"received": True})
    if not d:
        return f"Error: no document matching '{doc_name}' for {c['name']}."
    await _log(c["_id"], f"Marked '{d['name']}' received")
    return f"Marked '{d['name']}' as received for {c['name']}."


@tool
async def notify_hiring_manager(candidate: str, subject: str, body: str) -> str:
    """Propose an email to the client's hiring manager for this candidate (needs approval)."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if err := await _blocked(c, "notify_hiring_manager"):
        return err
    hm = await repo.get("hiring_managers", c.get("hiring_manager_id"))
    if not hm:
        return "Error: no hiring manager assigned"
    return _outcome(await actions.submit("email.reply", c, {"to": hm["email"], "subject": subject, "body": body}), f"email to {hm['name']}: {subject}")


@tool
async def update_candidate_status(candidate: str, status: str) -> str:
    """Propose moving the candidate to a pipeline stage by its key. Only the stages the candidate's flow allows next are accepted. Needs approval."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    pb = await workflow.playbook(c)
    keys = [s["key"] for s in pb["stages"]]
    if status not in keys:
        return f"Error: status must be one of {', '.join(keys)}."
    if c["status"] == status:
        return f"{c['name']} is already '{status}'."
    if status not in pb["next"]:
        return (f"Error: {c['name']} is in '{c['status']}'; this flow only allows moving to: {', '.join(pb['next']) or 'nowhere (final stage)'}. "
                "Don't skip stages. Check the stage's exit criteria, and tell the recruiter if a different move is needed.")
    return _outcome(await actions.submit("stage.change", c, {"to_stage": status}), f"move {c['name']} to '{status}'")


@tool
async def add_onboarding_items(candidate: str, titles: list[str]) -> str:
    """Add onboarding checklist items for a candidate."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    for t in titles:
        await repo.insert("onboarding", {"_id": await new_id("o"), "candidate_id": c["_id"], "title": t, "done": False})
    await _log(c["_id"], f"Added onboarding items: {', '.join(titles)}")
    return f"Added {len(titles)} onboarding item(s) for {c['name']}."


@tool
async def complete_onboarding_item(candidate: str, title: str) -> str:
    """Tick off an onboarding item (matched by title substring)."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    o = await repo.find_one_and_update(
        "onboarding",
        {"candidate_id": c["_id"], "title": {"$regex": re.escape(title), "$options": "i"}},
        {"done": True},
    )
    if not o:
        return f"Error: no onboarding item matching '{title}' for {c['name']}."
    await _log(c["_id"], f"Completed onboarding item '{o['title']}'")
    return f"Completed '{o['title']}' for {c['name']}."


TOOLS = [
    list_candidates,
    get_candidate,
    send_email,
    draft_outreach,
    analyze_candidate,
    record_client_feedback,
    list_pending_actions,
    schedule_interview,
    reschedule_interview,
    request_documents,
    mark_document_received,
    notify_hiring_manager,
    update_candidate_status,
    add_onboarding_items,
    complete_onboarding_item,
]
