"""One description of a candidate for the model: their own flow, the rules of their current stage, and the recent thread.
Shared by the chat agent and the inbound-mail decision so both reason from the same facts."""
from .. import repo, workflow


def _stage_line(s: dict) -> str:
    return f"{s['key']} = {s['label']} ({s['kind']})"


async def candidate_context(c: dict) -> str:
    pb = await workflow.playbook(c)
    cur = pb["current"] or {}
    q = {"candidate_id": c["_id"]}
    docs = await repo.find("documents", q, limit=50)
    ivs = await repo.find("interviews", q, limit=20)
    msgs = list(reversed(await repo.find("messages", q, ("created_at", -1), 8)))
    lines = [
        f"Candidate {c['ref']}: {c['name']} - {c['role']}",
        f"Flow: {pb['flow']}. Stages in order: " + "; ".join(_stage_line(s) for s in pb["stages"]),
        f"Current stage: {c['status']} ({cur.get('label', c['status'])})",
        f"  Goal: {cur.get('goal') or '(none set)'}",
        f"  Done when: {cur.get('exit') or '(none set)'}",
        f"  Allowed next stages: {', '.join(pb['next']) or 'none (final stage)'}",
        "  Outward tools allowed here: " + (", ".join(cur.get("actions") or []) or "all"),
        "Profile: " + (", ".join(f"{k}={v}" for k, v in (c.get("profile") or {}).items() if v) or "nothing collected yet"),
        "Documents: " + (", ".join(f"{d['name']}={'received' if d['received'] else 'MISSING'}" for d in docs) or "none"),
        "Interviews: " + (", ".join(f"{i['starts_at']} ({i['status']})" for i in ivs) or "none"),
        "Recent thread (oldest first):",
    ]
    lines += [f"  [{m['direction']}] {m.get('subject', '')}: {(m.get('body') or '')[:300]}" for m in msgs] or ["  (no messages yet)"]
    return "\n".join(lines)
