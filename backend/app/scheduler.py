"""The in-process background loop (started in main.lifespan): per active tenant, poll monitored mailboxes, propose follow-ups for unanswered
outreach, and remind about interviews in the next 24h. Everything runs inside that tenant's context; mailbox work runs AS the mailbox owner.
Proposals go through actions.submit, so approval rules apply exactly as for the chat agent. Idempotency keys make every tick safe to repeat."""
import asyncio
import logging
from datetime import datetime, timedelta

from . import actions, repo
from .config import settings
from .db import now
from .inbound import sync_mailbox

log = logging.getLogger("tag.scheduler")
ACTIVE = {"$in": ["scheduled", "rescheduled"]}


async def followups() -> None:
    s = await actions.settings()
    stale = {"awaiting_reply": True, "created_at": {"$lt": now() - timedelta(hours=s["followup_after_hours"])}, "followup_step": {"$lt": s["max_followups"]}}
    t = await actions.template("followup")
    for m in await repo.find("messages", stale, limit=200):
        c = await repo.get("candidates", m["candidate_id"])
        kind = next((x["kind"] for x in await _stages() if x["key"] == c["status"]), "active") if c else None
        if not c or kind != "active":
            continue
        subject, body = actions.render(t, name=c["name"].split()[0], role=c["role"], recruiter="")  # the owner's name is added by signing in the template if wanted
        await actions.submit("email.followup", c, {"to": c["email"], "subject": subject, "body": body, "thread_id": m.get("thread_id"), "step": m["followup_step"] + 1},
                             template="followup", key=f"followup:{m['_id']}", source="scheduler")


async def _stages() -> list[dict]:
    from . import workflow
    return await workflow.stages()


async def reminders() -> None:
    t0 = datetime.now()
    t = await actions.template("reminder")
    for iv in await repo.find("interviews", {"status": ACTIVE, "starts_at": {"$gte": t0.strftime("%Y-%m-%dT%H:%M"), "$lt": (t0 + timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M")}}, limit=200):
        c = await repo.get("candidates", iv["candidate_id"])
        if not c:
            continue
        when = iv["starts_at"].replace("T", " ")
        subject, body = actions.render(t, name=c["name"].split()[0], role=c["role"], when=when, recruiter="")
        if await actions.submit("email.reminder", c, {"to": c["email"], "subject": subject, "body": body}, template="reminder", key=f"reminder:{iv['_id']}", source="scheduler"):
            await actions.notify(c.get("owner_member_id"), f"Interview with {c['name']} at {when}", c["_id"])


async def tick_tenant(tid: str) -> None:
    with repo.tenant_context(tid):
        await followups()
        await reminders()
        boxes = await repo.find("mailboxes", {"status": "connected", "monitor_enabled": True})
        owners = {m["_id"]: m for m in await repo.find("memberships", {"_id": {"$in": [b["owner_member_id"] for b in boxes]}, "status": "active"})}
    for b in boxes:
        o = owners.get(b["owner_member_id"])
        if not o:
            continue
        try:
            with repo.tenant_context(tid, actor=o["user_id"], member=(o["_id"], o["role"])):
                await sync_mailbox(b)
        except Exception:
            log.exception("mailbox sync failed (%s)", b["_id"])


async def tick() -> None:
    with repo.platform():
        tenants = await repo.find("tenants", {"status": "active"})
    for t in tenants:
        try:
            await tick_tenant(t["_id"])
        except Exception:
            log.exception("scheduler tick failed for %s", t["_id"])


async def loop() -> None:
    while True:
        await tick()
        await asyncio.sleep(settings.scheduler_interval_seconds)
