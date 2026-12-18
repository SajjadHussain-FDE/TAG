"""Agent tools. Each one does a DB write (+ activity log) and returns a short string.

Errors are returned as strings (not raised) so the model can read them and recover.
"Email" is simulated: it's a row in `messages`. Swap the bodies of _email/_notify_hm for
Gmail/Graph later without touching the graph.
"""
import re
from datetime import datetime

from langchain_core.tools import tool

from .. import repo
from ..db import new_id, now, ser
from ..models import STATUSES


# ---------- helpers ----------

async def find_candidate(ref: str) -> dict | None:
    """Resolve a candidate by id ("c1") or by (partial) name."""
    ref = (ref or "").strip()
    c = await repo.get("candidates", ref)
    if c:
        return c
    if not ref:
        return None
    matches = await repo.find("candidates", {"name": {"$regex": re.escape(ref), "$options": "i"}}, limit=5)
    return matches[0] if len(matches) == 1 else None


async def _log(candidate_id: str, text: str) -> None:
    await repo.insert(
        "activities", {"_id": await new_id("a"), "candidate_id": candidate_id, "text": text, "created_at": now()}
    )


async def _message(candidate_id: str, direction: str, to_addr: str, subject: str, body: str) -> None:
    await repo.insert(
        "messages",
        {
            "_id": await new_id("m"),
            "candidate_id": candidate_id,
            "direction": direction,
            "to_addr": to_addr,
            "subject": subject,
            "body": body,
            "created_at": now(),
        }
    )


async def _email(c: dict, subject: str, body: str) -> None:
    await _message(c["_id"], "out", c["email"], subject, body)


async def _notify_hm(c: dict, subject: str, body: str) -> str:
    hm = await repo.get("hiring_managers", c.get("hiring_manager_id"))
    if not hm:
        return "no hiring manager assigned"
    await _message(c["_id"], "internal", hm["email"], subject, body)
    return hm["name"]


def _valid_iso(s: str) -> str | None:
    """Normalise to wall-clock 'YYYY-MM-DDTHH:MM'; None if unparseable."""
    try:
        return datetime.fromisoformat(s.strip().replace("Z", "")).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def _nf(ref: str) -> str:
    return f"Error: no unique candidate matches '{ref}'. Use list_candidates to find the id."


# ---------- tools ----------

@tool
async def list_candidates() -> str:
    """List all candidates with id, name, role, status."""
    rows = await repo.find("candidates", limit=200)
    return "\n".join(f"{c['_id']}: {c['name']} - {c['role']} [{c['status']}]" for c in rows) or "none"


@tool
async def get_candidate(candidate: str) -> str:
    """Full picture of one candidate: status, documents, interviews, onboarding, recent messages.
    `candidate` is an id like "c1" or a name."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    q = {"candidate_id": c["_id"]}
    docs = await repo.find("documents", q, limit=50)
    ivs = await repo.find("interviews", q, limit=50)
    ob = await repo.find("onboarding", q, limit=50)
    msgs = await repo.find("messages", q, ("created_at", -1), 5)
    lines = [f"{c['_id']}: {c['name']} <{c['email']}> - {c['role']} [{c['status']}]"]
    lines.append("Documents: " + (", ".join(f"{d['name']}={'received' if d['received'] else 'MISSING'}" for d in docs) or "none"))
    lines.append("Interviews: " + (", ".join(f"{i['starts_at']} ({i['status']})" for i in ivs) or "none"))
    lines.append("Onboarding: " + (", ".join(f"{o['title']}={'done' if o['done'] else 'todo'}" for o in ob) or "none"))
    lines.append("Recent messages: " + (" | ".join(f"{m['direction']}: {m['subject']}" for m in msgs) or "none"))
    return "\n".join(lines)


@tool
async def send_email(candidate: str, subject: str, body: str) -> str:
    """Send an email to a candidate. `candidate` is an id like "c1" or a name."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    await _email(c, subject, body)
    await _log(c["_id"], f"Emailed {c['name']}: {subject}")
    return f"Email sent to {c['name']}."


@tool
async def schedule_interview(candidate: str, starts_at: str, duration_min: int = 45) -> str:
    """Schedule an interview. `starts_at` is local wall-clock ISO like 2026-12-22T14:00.
    Emails the candidate and notifies the hiring manager, and moves status to 'interview'."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    when = _valid_iso(starts_at)
    if not when:
        return f"Error: '{starts_at}' is not a valid ISO datetime (use YYYY-MM-DDTHH:MM)."
    hm = await repo.get("hiring_managers", c.get("hiring_manager_id"))
    await repo.insert(
        "interviews",
        {
            "_id": await new_id("i"),
            "candidate_id": c["_id"],
            "starts_at": when,
            "duration_min": duration_min,
            "status": "scheduled",
            "interviewer_id": hm["_id"] if hm else None,
            "interviewer": hm["name"] if hm else None,
            "note": "",
        },
    )
    await repo.update("candidates", {"_id": c["_id"]}, {"status": "interview"})
    await _email(
        c,
        f"Interview invitation - {c['role']}",
        f"Hi {c['name'].split()[0]},\n\nWe'd like to invite you to an interview on {when.replace('T', ' at ')} "
        f"({duration_min} min). Please confirm if this works for you.\n\nBest,\nTAG Recruiting",
    )
    hm_name = await _notify_hm(c, f"Interview scheduled: {c['name']}", f"{c['name']} ({c['role']}) is scheduled for {when.replace('T', ' ')}.")
    await _log(c["_id"], f"Scheduled interview for {when.replace('T', ' ')}; notified {hm_name}")
    return f"Interview scheduled for {c['name']} at {when}. Candidate emailed, hiring manager notified."


@tool
async def reschedule_interview(candidate: str, new_starts_at: str, reason: str = "") -> str:
    """Move the candidate's active (scheduled/rescheduled) interview to a new time.
    `new_starts_at` is local wall-clock ISO like 2026-12-23T11:00."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    when = _valid_iso(new_starts_at)
    if not when:
        return f"Error: '{new_starts_at}' is not a valid ISO datetime (use YYYY-MM-DDTHH:MM)."
    iv = await repo.find_one(
        "interviews",
        {"candidate_id": c["_id"], "status": {"$in": ["scheduled", "rescheduled"]}},
        ("starts_at", -1),
    )
    if not iv:
        return f"Error: {c['name']} has no active interview. Use schedule_interview instead."
    old = iv["starts_at"]
    await repo.update("interviews", {"_id": iv["_id"]}, {"starts_at": when, "status": "rescheduled", "note": reason})
    await _email(
        c,
        f"Interview rescheduled - {c['role']}",
        f"Hi {c['name'].split()[0]},\n\nYour interview has been moved from {old.replace('T', ' ')} to "
        f"{when.replace('T', ' ')}." + (f" Reason: {reason}." if reason else "") + "\n\nBest,\nTAG Recruiting",
    )
    hm_name = await _notify_hm(c, f"Interview rescheduled: {c['name']}", f"Moved from {old.replace('T', ' ')} to {when.replace('T', ' ')}. {reason}")
    await _log(c["_id"], f"Rescheduled interview {old.replace('T', ' ')} -> {when.replace('T', ' ')}; notified {hm_name}")
    return f"Interview for {c['name']} moved from {old} to {when}. Candidate emailed, hiring manager notified."


@tool
async def request_documents(candidate: str, doc_names: list[str]) -> str:
    """Ask a candidate for documents (creates the requirement if new) and email a follow-up."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if not doc_names:
        return "Error: doc_names is empty."
    for name in doc_names:
        existing = await repo.find_one(
            "documents", {"candidate_id": c["_id"], "name": {"$regex": f"^{re.escape(name)}$", "$options": "i"}}
        )
        if existing:
            await repo.update("documents", {"_id": existing["_id"]}, {"last_requested_at": now()})
        else:
            await repo.insert(
                "documents",
                {"_id": await new_id("d"), "candidate_id": c["_id"], "name": name, "received": False, "last_requested_at": now()},
            )
    listing = "\n".join(f"- {n}" for n in doc_names)
    await _email(
        c,
        "Documents needed to move forward",
        f"Hi {c['name'].split()[0]},\n\nCould you please send the following at your earliest convenience?\n{listing}\n\nThanks,\nTAG Recruiting",
    )
    await _log(c["_id"], f"Requested documents from {c['name']}: {', '.join(doc_names)}")
    return f"Requested {', '.join(doc_names)} from {c['name']} by email."


@tool
async def mark_document_received(candidate: str, doc_name: str) -> str:
    """Mark a candidate's document as received."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    d = await repo.find_one_and_update(
        "documents",
        {"candidate_id": c["_id"], "name": {"$regex": re.escape(doc_name), "$options": "i"}},
        {"received": True},
    )
    if not d:
        return f"Error: no document matching '{doc_name}' for {c['name']}."
    await _log(c["_id"], f"Marked '{d['name']}' received")
    return f"Marked '{d['name']}' as received for {c['name']}."


@tool
async def notify_hiring_manager(candidate: str, subject: str, body: str) -> str:
    """Send an internal note to the hiring manager responsible for this candidate."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    who = await _notify_hm(c, subject, body)
    await _log(c["_id"], f"Notified hiring manager ({who}): {subject}")
    return f"Hiring manager notified: {who}."


@tool
async def update_candidate_status(candidate: str, status: str) -> str:
    """Set pipeline status. One of: applied, screening, interview, offer, onboarding, hired, rejected."""
    c = await find_candidate(candidate)
    if not c:
        return _nf(candidate)
    if status not in STATUSES:
        return f"Error: status must be one of {', '.join(STATUSES)}."
    await repo.update("candidates", {"_id": c["_id"]}, {"status": status})
    await _log(c["_id"], f"Status {c['status']} -> {status}")
    return f"{c['name']} is now '{status}'."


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
    schedule_interview,
    reschedule_interview,
    request_documents,
    mark_document_received,
    notify_hiring_manager,
    update_candidate_status,
    add_onboarding_items,
    complete_onboarding_item,
]
