"""The one gate for everything the AI agent wants to DO. Anything outward-facing or status-changing is proposed as an `agent_actions` row
(pending) and only runs once a human approves it, or once a tenant rule says this kind may run by itself.

Auto-run needs all of: the kind is in the tenant's `auto` list AND is one of AUTO_OK (template-rendered, low-risk email) AND the mailbox owner switched
`auto_send_allowed` on for their own mailbox AND the daily cap isn't spent. Free-form replies, stage changes, client updates and interviews never auto-run.
A run is claimed atomically (pending -> executing), so a double click or two workers can't send twice; a crash mid-send leaves `executing`
(shown as stuck) and is never retried: a duplicate email is worse than a missing one.
Every step is written to the append-only `ai_events` (no route edits or deletes them) and mirrored into the candidate timeline."""
import re
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from . import access, repo, tenancy, workflow
from .activity import log_activity
from .db import new_id, now

EMAIL_KINDS = {"email.outreach", "email.followup", "email.reminder", "email.forward", "email.update", "email.reply", "interview.schedule", "interview.reschedule"}
AUTO_OK = {"email.outreach", "email.followup", "email.reminder", "email.forward"}  # never: free-form reply, client update, stage change, interviews
DEFAULT_SETTINGS = {"auto": [], "followup_after_hours": 48, "max_followups": 2, "daily_auto_cap": 50}

TEMPLATES = {  # shipped defaults; a tenant overrides one by saving a template with the same key (only templates.manage holders can)
    "outreach": {"subject": "Opportunity: {{role}}", "body": "Hi {{name}},\n\n{{note}}\n\nIf you're interested, reply to this email and we'll take it from there.\n\nBest,\n{{recruiter}}"},
    "followup": {"subject": "Re: {{role}}", "body": "Hi {{name}},\n\nJust checking in on my earlier note about the {{role}} role. Are you still interested?\n\nBest,\n{{recruiter}}"},
    "reminder": {"subject": "Reminder: interview {{when}}", "body": "Hi {{name}},\n\nA reminder that your interview for {{role}} is on {{when}}.\n\nBest,\n{{recruiter}}"},
    "update": {"subject": "Update on your {{role}} application", "body": "Hi {{name}},\n\n{{note}}\n\nBest,\n{{recruiter}}"},
    "forward": {"subject": "Candidate update: {{name}} ({{role}})", "body": "{{note}}\n\nCandidate: {{name}} <{{email}}>\nRole: {{role}}"},
}


async def template(key: str) -> dict | None:
    return await repo.find_one("email_templates", {"key": key}) or TEMPLATES.get(key)


def render(t: dict, **v) -> tuple[str, str]:
    fill = lambda s: re.sub(r"\{\{(\w+)\}\}", lambda m: str(v.get(m.group(1), "")), s)
    return fill(t["subject"]), fill(t["body"])


async def settings() -> dict:
    s = await repo.get("ai_settings", f"{tenancy.require_tenant()}-ai") or {}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in s.items() if k in DEFAULT_SETTINGS}}


async def event(type: str, actor_kind: str, candidate_id: str | None = None, action_id: str | None = None, detail: dict | None = None) -> None:
    await repo.insert("ai_events", {"_id": await new_id("ev"), "type": type, "actor_kind": actor_kind, "actor_id": tenancy.current_actor.get(),
                                    "candidate_id": candidate_id, "action_id": action_id, "detail": detail or {}, "at": now()})


async def notify(member_id: str | None, text: str, candidate_id: str | None = None, action_id: str | None = None) -> None:
    if member_id:
        await repo.insert("notifications", {"_id": await new_id("n"), "member_id": member_id, "text": text, "candidate_id": candidate_id,
                                            "action_id": action_id, "read": False, "at": now()})


async def action_filter() -> dict:
    s = await access.scope()
    return {} if s.everything else {"$or": [{"owner_member_id": {"$in": sorted(s.members)}}, {"created_by": tenancy.current_actor.get()}]}


async def _auto_ok(a: dict) -> bool:
    from . import mail
    s = await settings()
    if a["kind"] not in AUTO_OK or a["kind"] not in s["auto"] or not a.get("template"):
        return False
    mb = await mail.mailbox_for(a["owner_member_id"])
    if not mb or not mb.get("auto_send_allowed"):
        return False
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return await repo.count("agent_actions", {"decided_kind": "rule", "decided_at": {"$gte": today}}) < s["daily_auto_cap"]


async def submit(kind: str, candidate: dict | None, payload: dict, *, template: str | None = None, owner: str | None = None,
                 key: str | None = None, source: str = "agent") -> dict | None:
    """Propose an action. Returns the stored action (pending, or already executed/failed if a rule let it run), or None if `key` was already proposed."""
    me = tenancy.current_member.get()
    owner = owner or (candidate or {}).get("owner_member_id") or (me[0] if me else None)
    a = {"_id": await new_id("ac"), "kind": kind, "status": "pending", "candidate_id": candidate["_id"] if candidate else None, "owner_member_id": owner,
         "payload": payload, "template": template, "source": source, "idempotency_key": key, "created_by": tenancy.current_actor.get(),
         "created_at": now(), "decided_by": None, "decided_kind": None, "decided_at": None, "result": None, "error": None}
    try:
        await repo.insert("agent_actions", a)
    except DuplicateKeyError:
        return None
    actor = "agent" if source == "agent" else "system"
    await event("suggested", actor, a["candidate_id"], a["_id"], {"kind": kind, "source": source, "template": template})
    if candidate:
        await log_activity(candidate["_id"], f"AI suggested: {preview(a)}", "ai", {"action_id": a["_id"]})
    if await _auto_ok(a):
        return await run(a, "rule")
    await notify(owner, f"Approval needed: {preview(a)}", a["candidate_id"], a["_id"])
    return a


def preview(a: dict) -> str:
    p = a["payload"]
    return f"{a['kind']} - {p.get('subject') or p.get('to_stage') or p.get('starts_at') or ''}".strip(" -")


async def run(a: dict, decided_kind: str) -> dict:
    """Claim and execute. `decided_kind` is 'user' or 'rule'. Raises 409 if someone else already decided this action."""
    got = await repo.find_one_and_update("agent_actions", {"_id": a["_id"], "status": "pending"},
                                         {"status": "executing", "decided_by": tenancy.current_actor.get(), "decided_kind": decided_kind, "decided_at": now()})
    if not got:
        raise HTTPException(409, "Already decided")
    await event("approved" if decided_kind == "user" else "auto_approved", decided_kind, a["candidate_id"], a["_id"])
    try:
        result = await EXECUTORS[a["kind"]](a)
        fields = {"status": "executed", "result": result, "executed_at": now()}
        await event("executed", "system", a["candidate_id"], a["_id"], {"result": result})
        if a["candidate_id"]:
            await log_activity(a["candidate_id"], f"Done: {preview(a)}", "ai", {"action_id": a["_id"]})
    except Exception as e:  # shown to the approver; never retried automatically
        fields = {"status": "failed", "error": str(e)[:300]}
        await event("failed", "system", a["candidate_id"], a["_id"], {"error": fields["error"]})
    await repo.update("agent_actions", {"_id": a["_id"]}, fields)
    return {**a, **fields}


async def approve(aid: str, edit: dict | None = None) -> dict:
    from . import mail
    a = await repo.find_one("agent_actions", {"_id": aid, **await action_filter()})
    if not a:
        raise HTTPException(404, "Action not found")
    me, s = tenancy.current_member.get()[0], await access.scope()
    if a["kind"] in EMAIL_KINDS:  # sent from the owner's own mailbox, so only the owner may release it
        if a["owner_member_id"] != me:
            raise HTTPException(403, "Only the owner of the sending mailbox can approve emails")
        if not await mail.mailbox_for(me):
            raise HTTPException(409, "Connect a mailbox (with sending on) first")
    elif not (s.everything or a["owner_member_id"] in s.members):
        raise HTTPException(404, "Action not found")
    if a["status"] != "pending":
        raise HTTPException(409, "Already decided")
    if edit:
        before = {k: a["payload"].get(k) for k in edit}
        if a["kind"] not in EMAIL_KINDS or set(edit) - {"subject", "body"}:
            raise HTTPException(422, "Only the subject and body of an email can be edited")
        a["payload"] = {**a["payload"], **edit}
        await repo.update("agent_actions", {"_id": aid, "status": "pending"}, {"payload": a["payload"], "template": None})  # edited text is no longer a vetted template
        await event("edited", "user", a["candidate_id"], aid, {"before": before, "after": edit})
    return await run(a, "user")


async def reject(aid: str, reason: str = "") -> None:
    a = await repo.find_one("agent_actions", {"_id": aid, **await action_filter()})
    if not a:
        raise HTTPException(404, "Action not found")
    if not await repo.update("agent_actions", {"_id": aid, "status": "pending"}, {"status": "rejected", "decided_by": tenancy.current_actor.get(), "decided_kind": "user", "decided_at": now(), "error": reason}):
        raise HTTPException(409, "Already decided")
    await event("rejected", "user", a["candidate_id"], aid, {"reason": reason})
    if a["candidate_id"]:
        await log_activity(a["candidate_id"], f"AI suggestion rejected: {preview(a)}", "ai", {"action_id": aid})


# ---------- executors ----------

def ics(uid: str, starts_at: str, minutes: int, summary: str, organizer: str, attendee: str, seq: int = 0) -> bytes:
    """A calendar invite (works in Gmail, Outlook, Apple). Times are the app's wall-clock, so the event is floating (no timezone).
    Rescheduling reuses the same UID with a higher SEQUENCE, which makes calendars move the existing event."""
    t = datetime.fromisoformat(starts_at)
    f = lambda d: d.strftime("%Y%m%dT%H%M%S")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TAG//EN", "METHOD:REQUEST", "BEGIN:VEVENT", f"UID:{uid}@tag", f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
             f"DTSTART:{f(t)}", f"DTEND:{f(t + timedelta(minutes=minutes))}", f"SEQUENCE:{seq}", f"SUMMARY:{summary}", f"ORGANIZER:mailto:{organizer}",
             f"ATTENDEE;RSVP=TRUE:mailto:{attendee}", "END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(lines) + "\r\n").encode()


async def _send(a: dict, extra: list | None = None) -> str:
    from . import mail
    p, c = a["payload"], await repo.get("candidates", a["candidate_id"])
    mb = await mail.mailbox_for(a["owner_member_id"])
    if not mb:
        raise RuntimeError("The owner has no mailbox with sending on")
    files = [f for fid in p.get("attachment_file_ids", []) if (f := await repo.read_file(fid))]
    sent = await mail.send(mb, p["to"], p["subject"], p["body"], p.get("thread_id"), [(m["name"], d) for d, m in files] + (extra or []))
    mid = await new_id("m")
    await repo.insert("messages", {"_id": mid, "candidate_id": c["_id"], "direction": "internal" if a["kind"] == "email.forward" else "out", "to_addr": p["to"],
                                   "subject": p["subject"], "body": p["body"], "created_at": now(), "mailbox_id": mb["_id"], "provider_msg_id": sent["id"],
                                   "thread_id": sent.get("thread_id"), "action_id": a["_id"],
                                   "awaiting_reply": a["kind"] in ("email.outreach", "email.followup"), "followup_step": p.get("step", 0)})
    if a["kind"] == "email.followup":  # only the newest chaser is the one we wait on
        await repo.update_many("messages", {"candidate_id": c["_id"], "awaiting_reply": True, "_id": {"$ne": mid}}, {"awaiting_reply": False})
    return f"sent to {p['to']}"


async def _stage(a: dict) -> str:
    c = await repo.get("candidates", a["candidate_id"])
    if a["payload"]["to_stage"] not in await workflow.keys(await workflow.flow_of(c)):
        raise RuntimeError("That stage no longer exists")
    await workflow.move_stage(c, a["payload"]["to_stage"])
    return f"moved to {a['payload']['to_stage']}"


async def _interview(a: dict) -> str:
    from . import mail
    p, c = a["payload"], await repo.get("candidates", a["candidate_id"])
    mb = await mail.mailbox_for(a["owner_member_id"])
    if a["kind"] == "interview.reschedule":
        iv = await repo.get("interviews", p["interview_id"])
        if not iv or iv["candidate_id"] != c["_id"]:
            raise RuntimeError("Interview not found")
        await repo.update("interviews", {"_id": iv["_id"]}, {"starts_at": p["starts_at"], "status": "rescheduled", "note": p.get("reason", "")})
        iid, minutes, seq = iv["_id"], iv.get("duration_min", 45), 1 + await repo.count("agent_actions", {"kind": "interview.reschedule", "candidate_id": c["_id"], "status": "executed"})
    else:
        hm = await repo.get("hiring_managers", c.get("hiring_manager_id"))
        iid, minutes, seq = await new_id("i"), p.get("duration_min", 45), 0
        await repo.insert("interviews", {"_id": iid, "candidate_id": c["_id"], "starts_at": p["starts_at"], "duration_min": minutes, "status": "scheduled", "round": "", "mode": "video",
                                         "interviewer_id": hm["_id"] if hm else None, "interviewer": hm["name"] if hm else None, "note": "", "result": None, "feedback": ""})
        if c["status"] != "interview" and "interview" in await workflow.keys(await workflow.flow_of(c)):
            await workflow.move_stage(c, "interview")
    invite = ics(iid, p["starts_at"], minutes, f"Interview - {c['role']}", mb["address"] if mb else "", c["email"], seq)
    return await _send(a, [("interview.ics", invite)])


EXECUTORS = {**{k: _send for k in EMAIL_KINDS if not k.startswith("interview.")}, "stage.change": _stage,
             "interview.schedule": _interview, "interview.reschedule": _interview}
