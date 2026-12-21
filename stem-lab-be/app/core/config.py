from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEVELOPMENT_SECRET_KEY = "development-only-secret-change-me-123"
# Values shipped in the repository; never acceptable outside development.
PLACEHOLDER_SECRET_KEYS = {DEVELOPMENT_SECRET_KEY, "replace_with_a_random_secret_at_least_32_characters"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="STEM Reasoning Lab", alias="APP_NAME")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    cors_origins_raw: str = Field(
        default="http://localhost:3001,http://127.0.0.1:3001",
        alias="BACKEND_CORS_ORIGINS",
    )

    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-6-luna", alias="OPENAI_MODEL")
    openai_max_output_tokens: int = Field(default=1400, ge=128, le=8192, alias="OPENAI_MAX_OUTPUT_TOKENS")
    openai_reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] = Field(
        default="low",
        alias="OPENAI_REASONING_EFFORT",
    )
    openai_timeout_seconds: float = Field(default=120, gt=0, le=600, alias="OPENAI_TIMEOUT_SECONDS")
    self_consistency_samples: int = Field(default=5, ge=3, le=9, alias="SELF_CONSISTENCY_SAMPLES")
    database_url: str = Field(default="sqlite:///./stemlab.db", alias="DATABASE_URL")
    secret_key: str = Field(default=DEVELOPMENT_SECRET_KEY, alias="SECRET_KEY")
    access_token_minutes: int = Field(default=15, ge=5, le=1440, alias="ACCESS_TOKEN_MINUTES")
    refresh_token_days: int = Field(default=14, ge=1, le=90, alias="REFRESH_TOKEN_DAYS")
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    cookie_samesite: Literal["lax", "strict", "none"] = Field(default="lax", alias="COOKIE_SAMESITE")
    # Day boundary for streaks and the daily limit (students are in Vietnam by default).
    app_timezone: str = Field(default="Asia/Ho_Chi_Minh", alias="APP_TIMEZONE")
    # Model calls per user per local day; 0 turns the limit off. A guided analysis uses 1,
    # a self-consistency analysis uses one per sample (3-9).
    reason_daily_limit: int = Field(default=100, ge=0, le=100000, alias="REASON_DAILY_LIMIT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    # Analyses one API process runs at once; further requests get 503 instead of queueing.
    max_concurrent_analyses: int = Field(default=8, ge=1, le=200, alias="MAX_CONCURRENT_ANALYSES")
    # Model calls across all users per local day (0 = no cap). Protects the OpenAI bill.
    global_daily_call_limit: int = Field(default=0, ge=0, alias="GLOBAL_DAILY_CALL_LIMIT")
    # Per client IP: attempts allowed per window (in-memory, per API process).
    login_rate_limit: int = Field(default=10, ge=1, alias="LOGIN_RATE_LIMIT")
    login_rate_window_seconds: int = Field(default=300, ge=1, alias="LOGIN_RATE_WINDOW_SECONDS")
    register_rate_limit: int = Field(default=5, ge=1, alias="REGISTER_RATE_LIMIT")
    register_rate_window_seconds: int = Field(default=3600, ge=1, alias="REGISTER_RATE_WINDOW_SECONDS")
    db_pool_size: int = Field(default=10, ge=1, le=100, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=10, ge=0, le=100, alias="DB_MAX_OVERFLOW")

    @field_validator("app_timezone")
    @classmethod
    def _valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown APP_TIMEZONE: {value}") from exc
        return value

    @model_validator(mode="after")
    def _check_security(self) -> Settings:
        if len(self.secret_key) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters.")
        if self.is_production and self.secret_key in PLACEHOLDER_SECRET_KEYS:
            raise ValueError("Set SECRET_KEY to a random value outside development.")
        if self.is_production and not self.cookie_secure:
            logging.getLogger(__name__).warning(
                "COOKIE_SECURE is false outside development: the refresh cookie is sent over plain HTTP."
            )
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SAMESITE=none requires COOKIE_SECURE=true.")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment.lower() not in {"development", "test"}

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)

    @property
    def cors_origins(self) -> list[str]:
        return [item.strip() for item in self.cors_origins_raw.split(",") if item.strip()]

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
