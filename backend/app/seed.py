from datetime import datetime, timedelta

from . import repo
from .db import new_id, now


def _slot(days: int, hour: int) -> str:
    d = datetime.now() + timedelta(days=days)
    return d.replace(hour=hour, minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")


async def seed() -> None:
    """Demo data for the CURRENT tenant (call inside repo.tenant_context)."""
    if await repo.count("candidates") > 0:
        return

    hms = {}
    for name, email in [("Daniel Reyes", "daniel.reyes@example.com"), ("Meera Patel", "meera.patel@example.com")]:
        hid = await new_id("h")
        await repo.insert("hiring_managers", {"_id": hid, "name": name, "email": email})
        hms[name] = hid

    async def cand(name, role, status, hm, docs=(), notes=""):
        cid = await new_id("c")
        await repo.insert(
            "candidates",
            {
                "_id": cid,
                "name": name,
                "email": f"{name.lower().replace(' ', '.')}@example.com",
                "role": role,
                "hiring_manager_id": hms[hm],
                "status": status,
                "notes": notes,
                "created_at": now(),
            }
        )
        for dname, received in docs:
            await repo.insert(
                "documents",
                {"_id": await new_id("d"), "candidate_id": cid, "name": dname, "received": received, "last_requested_at": None},
            )
        return cid

    await cand("Priya Sharma", "Backend Engineer", "screening", "Daniel Reyes", [("Resume", True), ("ID proof", False)])
    marcus = await cand("Marcus Lee", "Product Designer", "interview", "Meera Patel", [("Resume", True), ("Portfolio", True)])
    aisha = await cand(
        "Aisha Khan", "Data Analyst", "onboarding", "Daniel Reyes",
        [("Signed offer letter", True), ("ID proof", True), ("Bank details", False)],
    )

    await repo.insert(
        "interviews",
        {
            "_id": await new_id("i"),
            "candidate_id": marcus,
            "starts_at": _slot(2, 11),
            "duration_min": 45,
            "status": "scheduled",
            "interviewer_id": hms["Meera Patel"],
            "interviewer": "Meera Patel",
            "note": "",
        },
    )
    for t, done in [("Send laptop request to IT", True), ("Create email account", False), ("Schedule day-1 orientation", False)]:
        await repo.insert("onboarding", {"_id": await new_id("o"), "candidate_id": aisha, "title": t, "done": done})
