"""Resumes uploaded for a job: keep the original, parse it in the background, let a recruiter check and correct the result.

There is no search across resumes on purpose: they are looked at per job."""
import asyncio
import csv
import hashlib
import io
import logging
import re
import zipfile
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import DuplicateKeyError

from . import files, jobs, llm, matching, repo, resume_parse, tenancy
from .activity import audit
from .auth import Principal, get_principal
from .db import new_id, now
from .paging import PageParams, envelope

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/resumes", dependencies=[Depends(get_principal)])

Source = Literal["Naukri upload", "Internal repository", "Other"]
MAX_BATCH = 100  # resumes per upload
MAX_ZIP = 50 * 1024 * 1024
MAX_UNZIPPED = 100 * 1024 * 1024
BATCH_TYPES = {
    "zip": "application/zip", "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
AI_TIMEOUT = 90  # nobody is waiting on this request, and resumes are longer than JDs


# ---------- batches ----------

def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def unzip(data: bytes) -> tuple[list[tuple[str, bytes]], list[dict]]:
    """(resumes, skipped). Sizes are checked before anything is unpacked."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HTTPException(422, "This is not a readable ZIP file")
    entries = []
    for i in z.infolist():
        parts = i.filename.replace("\\", "/").split("/")
        if not i.is_dir() and "__MACOSX" not in parts and not parts[-1].startswith((".", "~$")):
            entries.append((parts[-1], i))
    if len(entries) > MAX_BATCH:
        raise HTTPException(422, f"The ZIP holds more than {MAX_BATCH} files. Split it up.")
    if sum(i.file_size for _, i in entries) > MAX_UNZIPPED:
        raise HTTPException(422, "The ZIP is too large once unpacked. Split it up.")
    out, skipped = [], []
    for name, info in entries:
        if _ext(name) not in files.TYPES:
            skipped.append({"name": name, "reason": "not a resume file type"})
        elif info.file_size > files.MAX_BYTES:
            skipped.append({"name": name, "reason": "larger than 10 MB"})
        else:
            try:
                body = z.read(info)
            except Exception:  # encrypted or damaged
                skipped.append({"name": name, "reason": "could not be unpacked (password protected?)"})
                continue
            if body:
                out.append((name, body))
            else:
                skipped.append({"name": name, "reason": "empty"})
    return out, skipped


def sheet_rows(name: str, data: bytes) -> list[tuple[str, bytes]]:
    """Each spreadsheet row becomes a small text "resume" of `Header: value` lines, so no column mapping is needed."""
    try:
        if _ext(name) == "csv":
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1252", "replace")
            rows = iter(csv.reader(io.StringIO(text)))
        else:
            from openpyxl import load_workbook
            rows = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True)
        headers = [str(h or "").strip() for h in next(rows, [])]
        out = []
        for number, row in enumerate(rows, start=2):
            lines = [f"{h or 'Column'}: {v}" for h, v in zip(headers, (str(c if c is not None else "").strip() for c in row)) if v]
            if not lines:
                continue
            if len(out) == MAX_BATCH:
                raise HTTPException(422, f"The sheet has more than {MAX_BATCH} candidates. Split it up.")
            out.append((f"{name.rsplit('.', 1)[0][:80]} row {number}.txt", "\n".join(lines).encode()))
        return out
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Could not read this spreadsheet")


# ---------- parsing in the background ----------

_save = asyncio.Lock()  # so two copies of one person in a batch cannot miss each other
drain = jobs.drain


def enqueue(tenant_id: str, rid: str) -> None:
    jobs.spawn(tenant_id, _run, rid)


async def resume_pending() -> None:
    """At startup: whatever a restart interrupted goes back in the queue."""
    with repo.platform():
        pending = await repo.find("resumes", {"status": {"$in": ["Uploaded", "Parsing"]}})
        await repo.update_many("resumes", {"status": "Parsing"}, {"status": "Uploaded"})
    for r in pending:
        enqueue(r["tenant_id"], r["_id"])


async def _run(rid: str) -> None:
    try:
        await _parse(rid)
    except Exception as e:
        if isinstance(e, HTTPException):
            reason = e.detail
        elif isinstance(e, ValueError):
            reason = str(e)
        else:
            log.exception("parsing %s failed", rid)
            reason = "Parsing failed unexpectedly. Retry it."
        await repo.update("resumes", {"_id": rid}, {"status": "Failed", "error": reason})


async def _parse(rid: str) -> None:
    r = await repo.find_one_and_update("resumes", {"_id": rid, "status": "Uploaded"}, {"status": "Parsing", "error": ""})
    if not r:
        return
    got = await repo.read_file(r["fileId"])
    if not got:
        raise ValueError("The original file is missing. Upload it again.")
    text = await asyncio.to_thread(resume_parse.extract_text, _ext(r["fileName"]), got[0])
    masked, contacts = resume_parse.mask(text)
    x = await llm.ask(resume_parse.Resume, resume_parse.PROMPT, masked, timeout=AI_TIMEOUT, busy_waits=(5, 20))
    if not x.is_resume:
        raise ValueError("This does not look like a resume.")
    out = resume_parse.build(x, masked, r["fileName"].rsplit(".", 1)[0])
    out["email"] = (contacts["email"] or [""])[0]
    out["phone"] = (contacts["phone"] or [""])[0]
    out["profile"]["links"] = contacts["link"]
    if not (out["email"] or out["phone"]):
        out["warnings"].append("No email or phone number was found.")
    async with _save:
        current = await repo.get("resumes", rid)
        kept = {k: v for k, v in out.items() if k not in current.get("corrected", [])}  # a person's fix always wins
        await repo.update("resumes", {"_id": rid}, {**kept, "text": masked, "status": "Parsed", "parsedAt": now()})
    jd = await repo.find_one("jds", {"ref": r["jd"]})
    if jd and jd["status"] == "Active":
        await matching.queue(rid)


# ---------- API ----------

async def _jd(ref: str) -> dict:
    j = await repo.find_one("jds", {"ref": ref})
    if not j:
        raise HTTPException(404, "Job description not found")
    return j


async def _resume(ref: str) -> dict:
    r = await repo.find_one("resumes", {"ref": ref})
    if not r:
        raise HTTPException(404, "Resume not found")
    return r


async def _same_person(r: dict) -> list[str]:
    """Other uploads for the same job with this email or phone."""
    match = [{f: r[f]} for f in ("email", "phone") if r.get(f)]
    if not match:
        return []
    others = await repo.find("resumes", {"jd": r["jd"], "_id": {"$ne": r["_id"]}, "$or": match})
    return [f"Same email or phone as {o['ref']} ({o['fileName']})." for o in others]


async def _create(j: dict, name: str, data: bytes, source: str) -> dict | None:
    """None when this exact file is already on this job."""
    digest = hashlib.sha256(data).hexdigest()
    if await repo.find_one("resumes", {"jd": j["ref"], "fileHash": digest}):
        return None
    rid = await new_id("res")
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)[-100:]
    file_id = await repo.put_file(name, files.TYPES[_ext(name)], data, "resume", rid)
    r = {"_id": rid, "ref": f"RES-{20000 + int(rid.rsplit('-res', 1)[1])}", "jd": j["ref"], "jdTitle": j["title"], "source": source,
         "name": name.rsplit(".", 1)[0], "fileName": name, "fileId": file_id, "fileHash": digest, "status": "Uploaded", "error": "",
         "uploadedAt": now()}
    try:
        await repo.insert("resumes", r)
    except DuplicateKeyError:  # the same file arrived twice at once
        await repo.delete_file(file_id)
        return None
    await audit("resume.upload", "resume", rid, {"jd": j["ref"]})
    return r


@router.put("")
async def upload(jd: str, filename: str, request: Request, source: Source = "Other"):
    j = await _jd(jd)
    limit = MAX_ZIP if filename.lower().endswith(".zip") else files.MAX_BYTES
    name, ext, data = await files.read(request, filename, limit, files.TYPES | BATCH_TYPES)
    skipped: list[dict] = []
    if ext == "zip":
        items, skipped = await asyncio.to_thread(unzip, data)
    elif ext in BATCH_TYPES:
        items = await asyncio.to_thread(sheet_rows, name, data)
        if items:
            await repo.put_file(name, BATCH_TYPES[ext], data, "resume-batch", j["_id"])  # the sheet itself, unchanged
    else:
        items = [(name, data)]
    if not items and not skipped:
        raise HTTPException(422, "No candidates were found in this file")
    created = []
    for item_name, body in items:
        r = await _create(j, item_name, body, source)
        if r:
            created.append(r)
        else:
            skipped.append({"name": item_name, "reason": "already uploaded for this job"})
    for r in created:
        enqueue(tenancy.require_tenant(), r["_id"])
    return {"items": [resume_parse.public(r) for r in created], "skipped": skipped}


@router.get("")
async def list_resumes(jd: str = "", status: str = "", p: PageParams = Depends()):
    query = {k: v for k, v in (("jd", jd), ("status", status)) if v}
    rows = await repo.find("resumes", query, sort=("uploadedAt", -1), limit=p.limit, skip=p.skip)
    pending = await repo.count("resumes", {**({"jd": jd} if jd else {}), "status": {"$in": ["Uploaded", "Parsing"]}})
    return {**envelope([resume_parse.public(r) for r in rows], await repo.count("resumes", query), p), "pending": pending}


@router.get("/{ref}")
async def get_resume(ref: str):
    r = await _resume(ref)
    out = resume_parse.public(r, full=True)
    out["warnings"] = out["warnings"] + await _same_person(r)
    return out


@router.get("/{ref}/file")
async def original_file(ref: str):
    r = await _resume(ref)
    await audit("resume.download", "resume", r["_id"])
    return await files.download(r["fileId"])


class Corrections(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)
    email: str = Field("", max_length=200)
    phone: str = Field("", max_length=40)


@router.patch("/{ref}")
async def correct(ref: str, body: Corrections, who: Principal = Depends(get_principal)):
    r = await _resume(ref)
    changes = {k: v for k, v in body.model_dump().items() if v != r.get(k, "")}
    if changes:
        fields = {**changes, "corrected": sorted({*r.get("corrected", []), *changes}),
                  "history": [*r.get("history", []), {"by": who.name, "at": now(), "was": {k: r.get(k, "") for k in changes}}]}
        await repo.update("resumes", {"_id": r["_id"]}, fields)
        await audit("resume.correct", "resume", r["_id"], {"fields": list(changes)})
    return await get_resume(ref)


@router.post("/{ref}/retry")
async def retry(ref: str):
    r = await _resume(ref)
    # a parsed one can be read again too; its score then belongs to the old reading, so it is ranked afresh
    again = {"_id": r["_id"], "status": {"$in": ["Failed", "Parsed"]}}
    if not await repo.update("resumes", again, {"status": "Uploaded", "error": "", "matchStatus": "", "formatStatus": ""}):
        raise HTTPException(409, "This resume is already being read")
    await audit("resume.retry", "resume", r["_id"])
    enqueue(tenancy.require_tenant(), r["_id"])
    return resume_parse.public({**r, "status": "Uploaded", "error": ""})
