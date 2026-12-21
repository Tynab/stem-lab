from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import LearningAttempt, LearningStreak, MasteryRecord, Problem, User
from app.schemas.learning import AttemptRead, DashboardRead, MasteryRead

# An attempt still "processing" after this long lost its worker (restart, crash).
STALE_PROCESSING_AFTER = timedelta(minutes=10)


def local_today(tz: ZoneInfo) -> date:
    return datetime.now(tz).date()


def start_of_local_day_utc(tz: ZoneInfo) -> datetime:
    return datetime.combine(local_today(tz), time.min, tzinfo=tz).astimezone(UTC)


def lock_user(db: Session, user_id: str) -> None:
    """Serialise one user's analyses: quota checks and progress updates run one at a time.

    PostgreSQL takes a row lock until commit; SQLite already serialises writers.
    """
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def expire_stale_attempts(db: Session, user_id: str) -> None:
    cutoff = datetime.now(UTC) - STALE_PROCESSING_AFTER
    db.execute(
        update(LearningAttempt)
        .where(
            LearningAttempt.user_id == user_id,
            LearningAttempt.status == "processing",
            LearningAttempt.created_at < cutoff,
        )
        .values(status="failed"),
        execution_options={"synchronize_session": False},
    )


def has_running_attempt(db: Session, user_id: str) -> bool:
    return (
        db.scalar(
            select(func.count())
            .select_from(LearningAttempt)
            .where(LearningAttempt.user_id == user_id, LearningAttempt.status == "processing")
        )
        or 0
    ) > 0


def model_calls_today(db: Session, tz: ZoneInfo, user_id: str | None = None) -> int:
    """Model calls charged today (local day): completed and running attempts, not failed ones."""
    statement = select(func.coalesce(func.sum(LearningAttempt.model_calls), 0)).where(
        LearningAttempt.created_at >= start_of_local_day_utc(tz),
        LearningAttempt.status != "failed",
    )
    if user_id is not None:
        statement = statement.where(LearningAttempt.user_id == user_id)
    return int(db.scalar(statement) or 0)


def update_progress(db: Session, attempt: LearningAttempt, problem: Problem | None, tz: ZoneInfo) -> None:
    today = local_today(tz)
    streak = db.scalar(select(LearningStreak).where(LearningStreak.user_id == attempt.user_id))
    if streak is None:
        streak = LearningStreak(user_id=attempt.user_id, current_days=1, longest_days=1, last_activity_date=today)
        db.add(streak)
    elif streak.last_activity_date != today:
        streak.current_days = streak.current_days + 1 if streak.last_activity_date == today - timedelta(days=1) else 1
        streak.longest_days = max(streak.longest_days, streak.current_days)
        streak.last_activity_date = today

    # Mastery reflects the student's own answer, so it only moves when that answer
    # could be checked against a curated problem's answer key, and only on the first
    # graded attempt per problem: resubmitting the answer shown after an analysis
    # must not raise the score.
    if problem is None or attempt.student_verified is None:
        return
    earlier_graded = db.scalar(
        select(func.count())
        .select_from(LearningAttempt)
        .where(
            LearningAttempt.user_id == attempt.user_id,
            LearningAttempt.problem_id == problem.id,
            LearningAttempt.student_verified.is_not(None),
            LearningAttempt.id != attempt.id,
        )
    )
    if earlier_graded:
        return
    for skill in problem.skills:
        mastery = db.scalar(
            select(MasteryRecord).where(
                MasteryRecord.user_id == attempt.user_id,
                MasteryRecord.subject == attempt.subject,
                MasteryRecord.skill == skill,
            )
        )
        if mastery is None:
            mastery = MasteryRecord(
                user_id=attempt.user_id,
                subject=attempt.subject,
                skill=skill,
                attempts_count=0,
                correct_count=0,
                score=0.0,
            )
            db.add(mastery)
        mastery.attempts_count += 1
        if attempt.student_verified is True:
            mastery.correct_count += 1
        mastery.score = round(100 * mastery.correct_count / mastery.attempts_count, 1)


def list_attempts(db: Session, user_id: str, limit: int = 20) -> list[AttemptRead]:
    rows = db.execute(
        select(LearningAttempt, Problem.title)
        .outerjoin(Problem, LearningAttempt.problem_id == Problem.id)
        .where(LearningAttempt.user_id == user_id)
        .order_by(LearningAttempt.created_at.desc())
        .limit(limit)
    ).all()
    return [
        AttemptRead(
            id=attempt.id,
            problem_id=attempt.problem_id,
            problem_title=title or (attempt.custom_problem or "Bài tự nhập")[:100],
            subject=attempt.subject,  # type: ignore[arg-type]
            mode=attempt.mode,
            final_answer=attempt.final_answer,
            verified=attempt.verified,
            student_verified=attempt.student_verified,
            confidence=attempt.confidence,
            status=attempt.status,
            created_at=attempt.created_at,
        )
        for attempt, title in rows
    ]


def get_dashboard(db: Session, user_id: str, settings: Settings) -> DashboardRead:
    total = db.scalar(select(func.count()).select_from(LearningAttempt).where(LearningAttempt.user_id == user_id)) or 0
    verified = (
        db.scalar(
            select(func.count())
            .select_from(LearningAttempt)
            .where(
                LearningAttempt.user_id == user_id,
                LearningAttempt.status == "completed",
                LearningAttempt.verified.is_(True),
            )
        )
        or 0
    )
    checked = (
        db.scalar(
            select(func.count())
            .select_from(LearningAttempt)
            .where(LearningAttempt.user_id == user_id, LearningAttempt.student_verified.is_not(None))
        )
        or 0
    )
    correct = (
        db.scalar(
            select(func.count())
            .select_from(LearningAttempt)
            .where(LearningAttempt.user_id == user_id, LearningAttempt.student_verified.is_(True))
        )
        or 0
    )
    records = db.scalars(
        select(MasteryRecord).where(MasteryRecord.user_id == user_id).order_by(MasteryRecord.score.desc())
    ).all()
    streak = db.scalar(select(LearningStreak).where(LearningStreak.user_id == user_id))
    score = round(sum(item.score for item in records) / len(records), 1) if records else 0.0
    return DashboardRead(
        total_attempts=total,
        verified_attempts=verified,
        checked_attempts=checked,
        correct_attempts=correct,
        used_today=model_calls_today(db, settings.timezone, user_id),
        daily_limit=settings.reason_daily_limit,
        mastery_score=score,
        current_streak=_live_streak(streak, local_today(settings.timezone)),
        longest_streak=streak.longest_days if streak else 0,
        mastery=[
            MasteryRead(
                subject=item.subject,  # type: ignore[arg-type]
                skill=item.skill,
                attempts_count=item.attempts_count,
                correct_count=item.correct_count,
                score=item.score,
            )
            for item in records
        ],
    )


def _live_streak(streak: LearningStreak | None, today: date) -> int:
    # The stored count is only updated on activity; a gap of more than a day breaks it.
    if streak is None or streak.last_activity_date is None:
        return 0
    if streak.last_activity_date < today - timedelta(days=1):
        return 0
    return streak.current_days
