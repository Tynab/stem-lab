from __future__ import annotations

import pytest

from app.core.rate_limit import auth_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limits() -> None:
    # Every TestClient request comes from the same address ("testclient").
    auth_limiter.reset()
