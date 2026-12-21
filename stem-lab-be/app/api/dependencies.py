from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        user_id, token_version = decode_access_token(credentials.credentials, settings)
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc
    user = db.get(User, user_id)
    # A changed version means the user logged out or a stolen refresh token was detected.
    if user is None or not user.is_active or user.token_version != token_version:
        raise unauthorized
    return user


def client_ip(request: Request) -> str:
    # Behind a reverse proxy, uvicorn --proxy-headers fills request.client from
    # X-Forwarded-For when the proxy is listed in FORWARDED_ALLOW_IPS.
    return request.client.host if request.client else "unknown"
