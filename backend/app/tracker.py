"""Step 6: the table a recruiter mails about the selected candidates. What the resume says is filled in; the rest (notice
period, CTC and so on) is typed by a person and kept on the resume record under `tracker`, so reading it again keeps it."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from . import repo
from .activity import audit, worked_on
from .auth import get_principal
from .formatting import _selected

router = APIRouter(prefix="/api/tracker", dependencies=[Depends(get_principal)])


class Cells(BaseModel):
    """The columns. Only the ones sent are saved."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field("", max_length=200)
    phone: str = Field("", max_length=200)
    email: str = Field("", max_length=200)
    role: str = Field("", max_length=200)
    totalExp: str = Field("", max_length=200)
    relevantExp: str = Field("", max_length=200)
    employer: str = Field("", max_length=200)
    noticePeriod: str = Field("", max_length=200)
    location: str = Field("", max_length=200)
    preferredLocation: str = Field("", max_length=200)
    ctc: str = Field("", max_length=200)
    ectc: str = Field("", max_length=200)
    rateCard: str = Field("", max_length=200)


def _row(r: dict) -> dict:
    years = r.get("experience")
    read = {k: r.get(k) or "" for k in ("name", "phone", "email", "role", "employer", "location")}
    months = round((years or 0) * 12)  # written years.months, the way recruiters do: 14.10 is 14 years 10 months
    read["totalExp"] = f"{months // 12}.{months % 12:02d} Yrs" if months else ""
    # a typed value wins, including one typed as blank
    return {"candidateId": r["ref"], **{k: "" for k in Cells.model_fields}, **read, **r.get("tracker", {})}


@router.get("/{jd}")
async def rows(jd: str):
    _, found = await _selected(jd)
    return {"items": [_row(r) for r in found]}


@router.patch("/{jd}/{ref}")
async def save(jd: str, ref: str, body: Cells):
    _, (r,) = await _selected(jd, ref)
    changed = body.model_dump(exclude_unset=True)
    if changed:
        await repo.update("resumes", {"_id": r["_id"]}, {f"tracker.{k}": v for k, v in changed.items()})
        await audit("tracker.update", "resume", r["_id"], {"fields": list(changed)})
        await worked_on(jd)
    return _row({**r, "tracker": {**r.get("tracker", {}), **changed}})
