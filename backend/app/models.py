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

STATUSES = ["applied", "screening", "interview", "offer", "onboarding", "hired", "rejected"]
Status = Literal["applied", "screening", "interview", "offer", "onboarding", "hired", "rejected"]
InterviewStatus = Literal["scheduled", "rescheduled"]  # only values the code writes today
Direction = Literal["out", "in", "internal"]
DEFAULT_DOCS =["Resume", "ID proof"]


class CandidateIn(BaseModel):
    name: str
    email: str
    role: str
    hiring_manager_id: str | None = None


class StatusIn(BaseModel):
    status: Status


class ChatIn(BaseModel):
    message: str


class CandidateReplyIn(BaseModel):
    candidate_id: str
    message: str


class ReceivedIn(BaseModel):
    received: bool


class DoneIn(BaseModel):
    done: bool
