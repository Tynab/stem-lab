from __future__ import annotations

import logging
import math
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import client_ip, get_current_user
from app.core.config import Settings, get_settings
from app.core.rate_limit import auth_limiter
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
logger = logging.getLogger(__name__)
REFRESH_COOKIE = "stemlab_refresh"
REFRESH_COOKIE_PATH = "/api/auth"
# A rotated token presented again within this window is a parallel tab, not theft.
ROTATION_GRACE = timedelta(seconds=30)


def _rate_limit(key: str, limit: int, window_seconds: int) -> None:
    retry_after = auth_limiter.hit(key, limit, window_seconds)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Em thử quá nhiều lần. Vui lòng đợi một lúc rồi thử lại.",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )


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


def _issue_session(
    user: User,
    response: Response,
    db: Session,
    settings: Settings,
    family_id: str | None = None,
) -> AuthRead:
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
    token = RefreshToken(user_id=user.id, token_hash=token_digest(raw_refresh), expires_at=expires_at)
    if family_id:
        token.family_id = family_id
    db.add(token)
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
    access_token, expires_in = create_access_token(user.id, user.token_version, settings)
    return AuthRead(access_token=access_token, expires_in=expires_in, user=UserRead.model_validate(user))


@router.post("/register", response_model=AuthRead, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthRead:
    _rate_limit(f"register:{client_ip(request)}", settings.register_rate_limit, settings.register_rate_window_seconds)
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email này đã được sử dụng.")
    if payload.role == "student" and payload.grade is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Học sinh cần chọn khối lớp.")
    user = User(
        email=email,
        name=payload.name,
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
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthRead:
    # Per address and per account, so one IP cannot sweep many accounts and many IPs
    # cannot hammer one account.
    _rate_limit(f"login-ip:{client_ip(request)}", settings.login_rate_limit, settings.login_rate_window_seconds)
    _rate_limit(f"login-email:{payload.email.lower()}", settings.login_rate_limit, settings.login_rate_window_seconds)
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
        if now - _as_utc(stored.revoked_at) <= ROTATION_GRACE:
            # Rotated a moment ago, e.g. two tabs refreshing at once. Keep the cookie:
            # the browser may already hold the newer token from the other request.
            # 409 tells the client to retry once with the cookie it now holds.
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phiên đăng nhập vừa được làm mới.")
        # An old token came back: it was copied. End every session from that sign-in
        # and invalidate all access tokens of the user.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == stored.family_id, RefreshToken.revoked_at.is_(None))
            # Backdated past the grace window so these tokens are never treated as a
            # parallel tab: presenting one later is handled as reuse again (401).
            .values(revoked_at=now - ROTATION_GRACE - timedelta(seconds=1)),
            execution_options={"synchronize_session": False},
        )
        db.execute(
            update(User).where(User.id == stored.user_id).values(token_version=User.token_version + 1),
            execution_options={"synchronize_session": False},
        )
        db.commit()
        logger.warning("Refresh token reuse detected for user %s; family revoked", stored.user_id)
        reused = JSONResponse(
            {"detail": "Phiên đăng nhập không còn hợp lệ. Vui lòng đăng nhập lại."},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
        _clear_refresh_cookie(reused, settings)
        return reused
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
    return _issue_session(user, response, db, settings, family_id=stored.family_id)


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
            # Access tokens are stateless; bumping the version makes them stop working now
            # instead of in up to ACCESS_TOKEN_MINUTES. Other devices renew theirs silently.
            db.execute(
                update(User).where(User.id == stored.user_id).values(token_version=User.token_version + 1),
                execution_options={"synchronize_session": False},
            )
            db.commit()
    _clear_refresh_cookie(response, settings)
    return MessageRead(message="Đã đăng xuất.")


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(user)
