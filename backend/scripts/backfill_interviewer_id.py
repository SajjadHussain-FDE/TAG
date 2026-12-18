"""One-off: set interviews.interviewer_id on rows that predate the field.

Run from backend/:  python -m scripts.backfill_interviewer_id [--apply]
Default is a dry run. Idempotent: rows that already have the field are skipped.
Works before the tenant migration (one legacy tenant) and after it (matches names inside each tenant only, never across tenants).
"""
import asyncio
import sys
from collections import defaultdict

from app import repo


async def run(apply: bool) -> tuple[list, list, list]:
    by_name = defaultdict(list)
    for h in await repo.find("hiring_managers"):
        by_name[h["name"]].append(h["_id"])

    setting, nulls, skipped = [], [], []
    for i in await repo.find("interviews", {"interviewer_id": {"$exists": False}}):
        name = i.get("interviewer")
        if name is None:
            nulls.append((i["_id"], None))
        elif len(by_name[name]) == 1:
            setting.append((i["_id"], by_name[name][0]))
        else:
            skipped.append(i["_id"])  # unmatched or ambiguous name: never guess

    if apply:
        for iid, hid in setting + nulls:
            await repo.update("interviews", {"_id": iid}, {"interviewer_id": hid})
    return setting, nulls, skipped


async def main(apply: bool) -> None:
    tenants = await repo.find("tenants")
    scopes = [t["_id"] for t in tenants] or [None]  # no tenants yet = legacy single-tenant DB
    verb = "set" if apply else "would set"
    for tid in scopes:
        if tid:
            with repo.tenant_context(tid):
                setting, nulls, skipped = await run(apply)
        else:
            setting, nulls, skipped = await run(apply)
        print(f"[{tid or 'legacy'}] {verb} {len(setting)} matched + {len(nulls)} null; skipped {len(skipped)} unmatched/ambiguous {skipped}")


if __name__ == "__main__":
    with repo.platform():  # whole-database tool; each tenant's pass is scoped by tenant_context
        asyncio.run(main("--apply" in sys.argv))
