"""Step 5: the selected resumes, cleaned up and written into the company template. State lives on the resume record:
`formatStatus` (Queued / Working / Done / Failed), `formatError`, `format` (blocks) and `formatUndone` (rewrites the
recruiter turned down). See profile.py for what the AI may and may not touch."""
import asyncio
import io
import logging
import re
import zipfile
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import access, jobs, llm, matching, profile, profile_docx, repo, scoring, tenancy
from .activity import audit, worked_on
from .auth import get_principal

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/format", dependencies=[Depends(get_principal)])

AI_TIMEOUT = 120
BATCH = 20
PLAIN = str.maketrans({0x2010: "-", 0x2011: "-", 0x00A0: " ", 0x202F: " ", 0x2009: " "})
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _key(r: dict) -> str:
    return scoring.digest(f"{profile.VERSION}\n{r.get('name')}\n{r.get('text', '')}")


# ---------- background ----------

async def queue(rid: str) -> None:
    await repo.update("resumes", {"_id": rid}, {"formatStatus": "Queued", "formatError": ""})
    jobs.spawn(tenancy.require_tenant(), _format, rid)


async def resume_pending() -> None:
    """At startup: whatever a restart interrupted goes back in the queue."""
    with repo.platform():
        pending = await repo.find("resumes", {"formatStatus": {"$in": ["Queued", "Working"]}})
        await repo.update_many("resumes", {"formatStatus": "Working"}, {"formatStatus": "Queued"})
    for r in pending:
        jobs.spawn(r["tenant_id"], _format, r["_id"])


async def _headings(lines: list[dict], name: str) -> dict[int, str]:
    headings, unknown = profile.headings_of(lines, name)
    if not unknown:
        return headings
    ask = "\n".join(f"{i}: {lines[i]['text']}  (followed by: {lines[i + 1]['text'][:80] if i + 1 < len(lines) else ''})" for i in unknown)
    named = {}
    try:
        x = await llm.ask(profile.Headings, profile.HEADINGS_PROMPT, ask, timeout=AI_TIMEOUT, busy_waits=(5, 20))
        named = {h.id: h.section for h in x.headings}
    except HTTPException as e:
        log.warning("heading names unavailable: %s", e.detail)
    for i in unknown:
        section = named.get(i, "other")  # unanswered: kept under its own title
        if section != "not_a_heading":
            headings[i] = section
    return headings


async def _ask_batch(batch: list[dict]) -> tuple[list[dict], HTTPException | None]:
    """Rewrites sentences in place where safe. Returns those the AI never answered for, and why if the call failed."""
    ask = "\n".join(f"{b['id']}: {b['original']}" for b in batch)
    try:
        x = await llm.ask(profile.Lines, profile.POLISH_PROMPT, ask, timeout=AI_TIMEOUT, busy_waits=(5, 20))
    except HTTPException as e:
        return batch, e
    answers: dict[int, str | None] = {}
    for line in x.lines:
        text = " ".join(line.text.translate(PLAIN).split())  # the model likes invisible look-alike hyphens and spaces
        answers[line.id] = None if line.id in answers else text  # twice = unusable
    missed = []
    for b in batch:
        new = answers.get(b["id"])
        if not new:
            missed.append(b)
            continue
        new = re.sub(rf"^{b['id']}\s*:\s*", "", new)
        if new != b["original"] and profile.safe_rewrite(b["original"], new):
            b["text"] = new
    return missed, None


async def _polish(blocks: list[dict]) -> int:
    """Every sentence is sent, and the unanswered ones once more. Returns how many were still never checked."""
    todo = left = [b for b in blocks if profile.polishable(b)]
    failure = None
    for size in (BATCH, BATCH // 2):  # a smaller batch often gets through where a big one did not
        results = await asyncio.gather(*(_ask_batch(left[i:i + size]) for i in range(0, len(left), size)))
        left = [b for missed, _ in results for b in missed]
        failure = next((e for _, e in results if e), failure)
    if failure and len(left) == len(todo):
        raise failure  # nothing at all was polished (bad key, no credit, provider down): say so
    return len(left)


async def _format(rid: str) -> None:
    r = await repo.find_one_and_update("resumes", {"_id": rid, "status": "Parsed", "formatStatus": "Queued"}, {"formatStatus": "Working"})
    if not r:
        return
    mine = {"_id": rid, "formatStatus": "Working"}  # "Read again" during the run resets it: then drop this result
    try:
        r["text"] = await matching._text(r)
        lines, left = profile.lines_of(r["text"], wrapped=r["fileName"].lower().endswith(".pdf"))
        blocks, _ = profile.blocks_of(lines, await _headings(lines, r["name"]), r["name"])
        unpolished = await _polish(blocks)
        result = {"key": _key(r), "blocks": blocks, "left": left, "unpolished": unpolished}
        await repo.update("resumes", mine, {"format": result, "formatStatus": "Done", "formatUndone": []})
    except Exception as e:
        if isinstance(e, HTTPException):
            reason = e.detail
        elif isinstance(e, ValueError):
            reason = str(e)
        else:
            log.exception("formatting %s failed", rid)
            reason = "Formatting failed unexpectedly. Try again."
        await repo.update("resumes", mine, {"formatStatus": "Failed", "formatError": reason})


# ---------- API ----------

async def _selected(jd: str, ref: str | None = None) -> tuple[dict, list[dict]]:
    j = await access.jd(jd)
    query = {"jd": jd, "status": "Parsed", "selected": True, **({"ref": ref} if ref else {})}
    rows = await repo.find("resumes", query, sort=("match.score", -1))
    if ref and not rows:
        raise HTTPException(404, "This candidate is not selected for this job")
    return j, rows


async def _done(jd: str, ref: str) -> tuple[dict, dict]:
    j, (r,) = await _selected(jd, ref)
    if r.get("formatStatus") != "Done":
        raise HTTPException(409, "This resume is not formatted yet")
    return j, r


def _file_name(r: dict, j: dict) -> str:
    stem = f"{r['name']}_{j.get('title', '')}_Intelligenz IT"
    return " ".join(re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", stem).split())[:150] + ".docx"


def _changes(r: dict) -> int:
    undone = set(r.get("formatUndone", []))
    return sum(b["text"] != b["original"] and b["id"] not in undone for b in (r.get("format") or {}).get("blocks", []))


@router.get("/{jd}")
async def status(jd: str):
    j, rows = await _selected(jd)
    return {"items": [{"candidateId": r["ref"], "name": r["name"], "status": r.get("formatStatus") or "",
                       "error": r.get("formatError", ""), "changes": _changes(r),
                       "unpolished": (r.get("format") or {}).get("unpolished", 0), "fileName": _file_name(r, j)} for r in rows]}


@router.post("/{jd}/run")
async def run(jd: str, again: bool = False, auto: bool = False):
    """Every selected resume that has no current result; with `again`, also those with unchecked lines.
    `auto` is the page starting this by itself: looking at a job is not working on it."""
    j, rows = await _selected(jd)
    todo = [r for r in rows if r.get("formatStatus") not in ("Queued", "Working")
            and not (r.get("formatStatus") == "Done" and r["format"]["key"] == _key(r)
                     and not (again and r["format"]["unpolished"]))]
    for r in todo:
        await queue(r["_id"])
    if todo:
        await audit("format.run", "jd", j["_id"], {"queued": len(todo)})
        if not auto:
            await worked_on(jd)
    return {"queued": len(todo)}


@router.get("/{jd}/files")
async def download_all(jd: str):
    """One ZIP with every ready resume of the selection."""
    j, rows = await _selected(jd)
    ready = [r for r in rows if r.get("formatStatus") == "Done"]
    if not ready:
        raise HTTPException(409, "No resume is ready yet")
    names = [_file_name(r, j) for r in ready]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for r, name in zip(ready, names):
            if names.count(name) > 1:  # two candidates with the same name
                name = f"{name.removesuffix('.docx')} {r['ref']}.docx"
            z.writestr(name, await _word(r))
    await audit("format.download_all", "jd", j["_id"], {"resumes": [r["ref"] for r in ready]})
    return Response(out.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(jd)}_profiles.zip"})


@router.get("/{jd}/{ref}")
async def preview(jd: str, ref: str):
    j, r = await _done(jd, ref)
    f, undone = r["format"], set(r.get("formatUndone", []))
    sections: list[dict] = []
    for b in f["blocks"]:
        fixed = profile.TITLES[b["section"]]
        title = b["title"] if fixed is None else fixed
        if not sections or sections[-1]["title"] != title:
            sections.append({"title": title, "blocks": []})
        sections[-1]["blocks"].append({"id": b["id"], "kind": b["kind"], "text": b["text"], "original": b["original"],
                                       "changed": b["text"] != b["original"], "undone": b["id"] in undone, "flag": b["flag"]})
    return {"name": r["name"], "fileName": _file_name(r, j), "sections": sections, "left": f["left"], "unpolished": f["unpolished"]}


class Undo(BaseModel):
    undo: list[int] = Field(max_length=2000)  # the whole list of rewrites to turn down


@router.patch("/{jd}/{ref}")
async def undo(jd: str, ref: str, body: Undo):
    _, r = await _done(jd, ref)
    await repo.update("resumes", {"_id": r["_id"]}, {"formatUndone": body.undo})
    await audit("format.undo", "resume", r["_id"], {"undone": len(body.undo)})
    await worked_on(jd)
    return {"ok": True}


async def _word(r: dict) -> bytes:
    undone = set(r.get("formatUndone", []))
    blocks = [b | {"text": b["original"]} if b["id"] in undone else b for b in r["format"]["blocks"]]
    return await asyncio.to_thread(profile_docx.build, r["name"], blocks)


@router.get("/{jd}/{ref}/file")
async def download(jd: str, ref: str):
    j, r = await _done(jd, ref)
    data = await _word(r)
    await audit("format.download", "resume", r["_id"], {"jd": jd})
    return Response(data, media_type=DOCX, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(_file_name(r, j))}"})
