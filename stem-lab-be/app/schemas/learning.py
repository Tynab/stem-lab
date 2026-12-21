from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.schemas.reasoning import Subject


class AttemptRead(BaseModel):
    id: str
    problem_id: str | None
    problem_title: str
    subject: Subject
    mode: str
    final_answer: str | None
    verified: bool | None
    student_verified: bool | None
    confidence: float | None
    status: str
    created_at: datetime


class MasteryRead(BaseModel):
    subject: Subject
    skill: str
    attempts_count: int
    correct_count: int
    score: float


class DashboardRead(BaseModel):
    total_attempts: int
    # Attempts where the AI answer passed the answer key.
    verified_attempts: int
    # Attempts where the student's own answer was checked, and how many were right.
    checked_attempts: int
    correct_attempts: int
    # Analyses used today (local day) and the daily cap; 0 means no cap.
    used_today: int
    daily_limit: int
    mastery_score: float
    current_streak: int
    longest_streak: int
    mastery: list[MasteryRead]
