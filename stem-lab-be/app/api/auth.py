from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import Settings, get_settings
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    create_refresh_token,
    hash_password,
    token_digest,
    verify_password,
)
from app.db.session import get_db
from app.models import RefreshToken, User
from app.schemas.auth import AuthRead, LoginRequest, MessageRead, RegisterRequest, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "stemlab_refresh"
REFRESH_COOKIE_PATH = "/api/auth"


def _as_utc(value: datetime) -> datetime:
    # SQLite returns naive datetimes even for timezone-aware columns.
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite=settings.cookie_samesite,
    )


def _issue_session(user: User, response: Response, db: Session, settings: Settings) -> AuthRead:
    now = datetime.now(UTC)
    # Drop this user's dead refresh tokens so the table does not grow forever.
    # Rotated tokens are kept for a day to tell a stale tab apart from an unknown token.
    db.execute(
        delete(RefreshToken).where(
            RefreshToken.user_id == user.id,
            or_(RefreshToken.expires_at < now, RefreshToken.revoked_at < now - timedelta(days=1)),
        ),
        execution_options={"synchronize_session": False},
    )
    raw_refresh = create_refresh_token()
    expires_at = now + timedelta(days=settings.refresh_token_days)
    db.add(RefreshToken(user_id=user.id, token_hash=token_digest(raw_refresh), expires_at=expires_at))
    db.commit()
    response.set_cookie(
        REFRESH_COOKIE,
        raw_refresh,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=REFRESH_COOKIE_PATH,
    )
    access_token, expires_in = create_access_token(user.id, settings)
    return AuthRead(access_token=access_token, expires_in=expires_in, user=UserRead.model_validate(user))


@router.post("/register", response_model=AuthRead, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthRead:
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email này đã được sử dụng.")
    if payload.role == "student" and payload.grade is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Học sinh cần chọn khối lớp.")
    user = User(
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        grade=payload.grade if payload.role == "student" else None,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        # Two sign-ups with the same email at the same time.
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email này đã được sử dụng.") from exc
    db.refresh(user)
    return _issue_session(user, response, db, settings)


@router.post("/login", response_model=AuthRead)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthRead:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    password_ok = verify_password(payload.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if user is None or not password_ok or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email hoặc mật khẩu không đúng.")
    return _issue_session(user, response, db, settings)


@router.post("/refresh", response_model=AuthRead)
def refresh(
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthRead | JSONResponse:
    if not refresh_cookie:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Không tìm thấy phiên đăng nhập.")
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_digest(refresh_cookie)))
    now = datetime.now(UTC)
    if stored is not None and stored.revoked_at is not None:
        # Already rotated, e.g. two tabs refreshing at once. Keep the cookie: the
        # browser may already hold the newer token from the other request.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Phiên đăng nhập đã được làm mới.")
    if stored is None or _as_utc(stored.expires_at) < now:
        # Headers set on the injected `response` are dropped when an HTTPException is
        # raised, so build the 401 here to make the cookie deletion reach the browser.
        expired = JSONResponse({"detail": "Phiên đăng nhập đã hết hạn."}, status_code=status.HTTP_401_UNAUTHORIZED)
        _clear_refresh_cookie(expired, settings)
        return expired
    user = db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tài khoản không khả dụng.")
    stored.revoked_at = now
    db.commit()
    return _issue_session(user, response, db, settings)


@router.post("/logout", response_model=MessageRead)
def logout(
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageRead:
    if refresh_cookie:
        stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_digest(refresh_cookie)))
        if stored is not None and stored.revoked_at is None:
            stored.revoked_at = datetime.now(UTC)
            db.commit()
    _clear_refresh_cookie(response, settings)
    return MessageRead(message="Đã đăng xuất.")


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(user)
