"""Upload/download plumbing for resumes and JDs. Bodies arrive as raw request bytes (`PUT ...?filename=cv.pdf`), so no multipart dependency.
Access is decided by the caller; storage is repo.put_file/read_file."""
import re

from fastapi import HTTPException, Request, Response

from . import repo

MAX_BYTES = 10 * 1024 * 1024
TYPES = {
    "pdf": "application/pdf", "doc": "application/msword", "txt": "text/plain", "rtf": "application/rtf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}  # shortcut: extension allow-list only, no content sniffing; add it if files are ever rendered inline instead of downloaded


async def read(request: Request, filename: str, limit: int = MAX_BYTES, types: dict = TYPES) -> tuple[str, str, bytes]:
    """(safe name, extension, bytes) of an allowed, non-empty upload no larger than `limit`."""
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", filename.replace("\\", "/").split("/")[-1])[:100]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in types:
        raise HTTPException(415, f"Allowed file types: {', '.join(sorted(types))}")
    too_big = f"File is larger than {limit // (1024 * 1024)} MB"
    if int(request.headers.get("content-length") or 0) > limit:
        raise HTTPException(413, too_big)
    buf = bytearray()
    async for chunk in request.stream():  # stop early even if Content-Length lied
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, too_big)
    if not buf:
        raise HTTPException(422, "The file is empty")
    return name, ext, bytes(buf)


async def store(request: Request, filename: str, kind: str, entity_id: str) -> str:
    name, ext, data = await read(request, filename)
    return await repo.put_file(name, TYPES[ext], data, kind, entity_id)


async def download(file_id: str | None) -> Response:
    got = await repo.read_file(file_id)
    if not got:
        raise HTTPException(404, "File not found")
    data, meta = got
    return Response(data, media_type=meta["content_type"], headers={
        "Content-Disposition": f'attachment; filename="{meta["name"]}"', "X-Content-Type-Options": "nosniff"})
