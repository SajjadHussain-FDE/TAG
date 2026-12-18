"""One-off: set interviews.interviewer_id on rows that predate the field.

Run from backend/:  python -m scripts.backfill_interviewer_id [--apply]
Default is a dry run. Idempotent: rows that already have the field are skipped.
"""
import asyncio
import sys
from collections import defaultdict

from app import repo


async def main(apply: bool) -> None:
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
    verb = "set" if apply else "would set"
    print(f"{verb} {len(setting)} matched + {len(nulls)} null; skipped {len(skipped)} unmatched/ambiguous {skipped}")


asyncio.run(main("--apply" in sys.argv))
