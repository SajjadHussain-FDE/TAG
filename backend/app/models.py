"""Collections (all docs use short string `_id`s, see db.new_id):

hiring_managers: {_id: "h1", name, email}
candidates:      {_id: "c1", name, email, role, hiring_manager_id, status, notes, created_at}
documents:       {_id: "d1", candidate_id, name, received, last_requested_at}
interviews:      {_id: "i1", candidate_id, starts_at (wall-clock "YYYY-MM-DDTHH:MM", tz-naive), duration_min,
                  status (InterviewStatus), interviewer_id -> hiring_managers, interviewer (display name), note}
onboarding:      {_id: "o1", candidate_id, title, done}
messages:        {_id: "m1", candidate_id, direction (Direction), to_addr, subject, body, created_at}
activities:      {_id: "a1", candidate_id, text, created_at}
counters:        {_id: "<id prefix>", n}   # backs db.new_id; global across all collections

All access goes through repo.py (the single place tenant scoping will be applied).
"""
from typing import Literal

from pydantic import BaseModel

# Pipeline stages are per-tenant data now (see workflow.py); a candidate's `status` is a stage key.
InterviewStatus = Literal["scheduled", "rescheduled", "completed", "cancelled", "no_show"]
InterviewResult = Literal["pass", "fail", "hold"]
Direction = Literal["out", "in", "internal"]
DEFAULT_DOCS =["Resume", "ID proof"]


class CandidateIn(BaseModel):
    name: str
    email: str
    role: str = ""  # taken from the job when job_id is given
    hiring_manager_id: str | None = None  # likewise: the job's client contact wins
    job_id: str | None = None
    phone: str = ""
    current_company: str = ""
    experience_years: float | None = None
    source: str = ""  # free text: Naukri, LinkedIn, referral...


class AssignIn(BaseModel):
    member_id: str | None = None  # null = unassigned pool


class BulkAssignIn(BaseModel):
    candidate_ids: list[str]
    member_id: str | None = None


class StatusIn(BaseModel):
    status: str  # validated against the tenant's workflow


class FeedbackIn(BaseModel):
    text: str
    decision: Literal["approved", "rejected", "hold"] | None = None


class InterviewIn(BaseModel):
    starts_at: str
    duration_min: int = 45
    round: str = ""
    mode: Literal["video", "phone", "onsite"] = "video"
    interviewer_id: str | None = None  # a client contact (hiring_managers)
    interviewer: str = ""
    note: str = ""


class InterviewPatch(BaseModel):
    status: InterviewStatus | None = None
    result: InterviewResult | None = None
    feedback: str | None = None
    starts_at: str | None = None


class ChatIn(BaseModel):
    message: str
    candidate_id: str | None = None  # set from a candidate's page: the agent then works that candidate's flow and stage


class CandidateReplyIn(BaseModel):
    candidate_id: str
    message: str


class ReceivedIn(BaseModel):
    received: bool


class DoneIn(BaseModel):
    done: bool
