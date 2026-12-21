from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models import LearningAttempt, Problem, ReasoningResult, User
from app.schemas.learning import AttemptRead, DashboardRead
from app.schemas.reasoning import HealthRead, ProblemRead, ReasoningRequest, ReasoningResponse, Subject
from app.services.learning import (
    expire_stale_attempts,
    get_dashboard,
    has_running_attempt,
    list_attempts,
    lock_user,
    model_calls_today,
    update_progress,
)
from app.services.openai_engine import (
    OpenAIConfigurationError,
    OpenAIEngine,
    OpenAIGenerationError,
    get_openai_engine,
)
from app.services.problem_bank import ProblemRecord
from app.services.reasoning import OffTopicError, sample_count, solve_problem

router = APIRouter()
logger = logging.getLogger(__name__)
# Analyses running in this process; each one may hold several OpenAI requests open.
_analysis_slots = threading.BoundedSemaphore(get_settings().max_concurrent_analyses)


def _mark_failed(db: Session, attempt: LearningAttempt) -> None:
    attempt.status = "failed"
    db.commit()


def get_engine(settings: Settings = Depends(get_settings)) -> OpenAIEngine:
    return get_openai_engine(settings)


@router.get("/health", response_model=HealthRead)
def health(settings: Settings = Depends(get_settings), db: Session = Depends(get_db)) -> HealthRead:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Health check could not reach the database")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable.") from exc
    return HealthRead(
        status="ok",
        app_name=settings.app_name,
        ai_provider="openai",
        model_ready=settings.openai_configured,
    )


@router.get("/problems", response_model=list[ProblemRead])
def problems(
    subject: Subject | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[ProblemRead]:
    statement = select(Problem).where(Problem.is_active.is_(True)).order_by(Problem.subject, Problem.id)
    if subject:
        statement = statement.where(Problem.subject == subject)
    return [ProblemRecord.from_model(item).public() for item in db.scalars(statement).all()]


@router.post("/reason", response_model=ReasoningResponse)
def reason(
    payload: ReasoningRequest,
    settings: Settings = Depends(get_settings),
    engine: OpenAIEngine = Depends(get_engine),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ReasoningResponse:
    problem = db.get(Problem, payload.problem_id) if payload.problem_id else None
    if payload.problem_id and (problem is None or not problem.is_active):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy bài tập.")
    record = ProblemRecord.from_model(problem) if problem else None
    calls = sample_count(payload, settings)

    # Check the limits and store the attempt in one short transaction, holding the
    # user's row lock so parallel requests cannot all pass the same check.
    lock_user(db, user.id)
    expire_stale_attempts(db, user.id)
    if has_running_attempt(db, user.id):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Em đang có một lượt phân tích chưa xong. Hãy đợi kết quả rồi gửi tiếp nhé.",
        )
    tz = settings.timezone
    if settings.reason_daily_limit and model_calls_today(db, tz, user.id) + calls > settings.reason_daily_limit:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Em đã dùng gần hết {settings.reason_daily_limit} lượt hôm nay; lượt này cần {calls}. "
                "Hãy chọn chế độ ít mẫu hơn hoặc quay lại vào ngày mai nhé."
            ),
        )
    if settings.global_daily_call_limit and model_calls_today(db, tz) + calls > settings.global_daily_call_limit:
        db.rollback()
        logger.warning("Global daily model-call limit reached")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Hệ thống đã dùng hết lượt phân tích hôm nay. Vui lòng quay lại vào ngày mai.",
        )
    attempt = LearningAttempt(
        user_id=user.id,
        problem_id=problem.id if problem else None,
        custom_problem=None if problem else payload.problem,
        subject=problem.subject if problem else payload.subject,
        grade=problem.grade if problem else payload.grade,
        difficulty=problem.difficulty if problem else payload.difficulty,
        mode=payload.mode,
        student_answer=payload.student_answer,
        student_final_answer=payload.student_final_answer,
        model_calls=calls,
    )
    db.add(attempt)
    # Commit and do not touch the session again until the model answers: the
    # connection goes back to the pool instead of sitting "idle in transaction".
    db.commit()

    if not _analysis_slots.acquire(blocking=False):
        _mark_failed(db, attempt)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Hệ thống đang bận. Vui lòng thử lại sau ít phút.",
        )
    try:
        result = solve_problem(request=payload, settings=settings, engine=engine, record=record)
    except OffTopicError as exc:
        _mark_failed(db, attempt)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except OpenAIConfigurationError as exc:
        _mark_failed(db, attempt)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except OpenAIGenerationError as exc:
        _mark_failed(db, attempt)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Reasoning failed for attempt %s", attempt.id)
        _mark_failed(db, attempt)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Không tạo được lời giải. Vui lòng thử lại.",
        ) from exc

    finally:
        _analysis_slots.release()

    result.attempt_id = attempt.id
    try:
        lock_user(db, user.id)
        attempt.final_answer = result.final_answer
        attempt.verified = result.verification.passed
        attempt.student_verified = result.student_verified
        attempt.confidence = result.confidence
        attempt.status = "completed"
        attempt.completed_at = datetime.now(UTC)
        db.add(
            ReasoningResult(
                attempt_id=attempt.id,
                model_id=result.model_id,
                execution_mode=result.execution_mode,
                content=result.model_dump(mode="json"),
                candidates=[item.model_dump(mode="json") for item in result.candidates],
                verification=result.verification.model_dump(mode="json"),
                misconception=result.misconception,
            )
        )
        update_progress(db, attempt, problem, settings.timezone)
        db.commit()
    except Exception as exc:
        logger.exception("Could not save the result of attempt %s", attempt.id)
        attempt_id = attempt.id
        db.rollback()
        failed_attempt = db.get(LearningAttempt, attempt_id)
        if failed_attempt is not None:
            failed_attempt.status = "failed"
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Không thể lưu kết quả học tập. Vui lòng thử lại.",
        ) from exc
    return result


@router.get("/me/attempts", response_model=list[AttemptRead])
def attempts(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AttemptRead]:
    return list_attempts(db, user.id, limit)


@router.get("/me/dashboard", response_model=DashboardRead)
def dashboard(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: User = Depends(get_current_user),
) -> DashboardRead:
    return get_dashboard(db, user.id, settings)
