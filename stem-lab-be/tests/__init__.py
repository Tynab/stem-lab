"""Test package.

Point the app at a throwaway SQLite database before any app module is imported,
so running the tests never touches a developer's local database or `.env` key.
"""

from __future__ import annotations

import os
import tempfile

_TEST_DB = os.path.join(tempfile.mkdtemp(prefix="stem-lab-tests-"), "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB}"
os.environ["OPENAI_API_KEY"] = ""
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-0123456789"
