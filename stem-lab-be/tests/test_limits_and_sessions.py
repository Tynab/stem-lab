"""Quotas, abuse limits, mastery rules and session revocation."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import update

from app.api import routes
from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.main import app
from app.models import LearningAttempt, RefreshToken
from tests.test_flows import FlowTestCase, answer_json, seed_problems


def settings_with(**values: object) -> Settings:
    return Settings(_env_file=None, OPENAI_API_KEY="test", **values)  # type: ignore[arg-type]


class QuotaTests(FlowTestCase):
    def use_settings(self, **values: object) -> None:
        app.dependency_overrides[get_settings] = lambda: settings_with(**values)

    def test_self_consistency_costs_one_call_per_sample(self) -> None:
        self.use_settings(REASON_DAILY_LIMIT=4)
        ok = self.reason(problem_id="physics-force-001", mode="self_consistency", samples=3)
        self.assertEqual(ok.status_code, 200, ok.text)
        dashboard = self.client.get("/api/me/dashboard", headers=self.headers).json()
        self.assertEqual(dashboard["used_today"], 3)
        blocked = self.reason(problem_id="physics-force-001", mode="self_consistency", samples=3)
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("cần 3", blocked.json()["detail"])
        # One guided call still fits.
        self.assertEqual(self.reason(problem_id="physics-force-001").status_code, 200)

    def test_failed_attempts_do_not_use_the_quota(self) -> None:
        self.use_settings(REASON_DAILY_LIMIT=1)
        self.fake.outputs = ["not json"]
        self.assertEqual(self.reason(problem_id="physics-force-001").status_code, 502)
        self.fake.outputs = [answer_json("2")]
        self.assertEqual(self.reason(problem_id="physics-force-001").status_code, 200)

    def test_one_running_analysis_per_student(self) -> None:
        user_id = self.client.get("/api/auth/me", headers=self.headers).json()["id"]
        with SessionLocal() as db:
            db.add(LearningAttempt(user_id=user_id, subject="math", grade=10, difficulty="foundation", mode="guided"))
            db.commit()
        response = self.reason(problem_id="physics-force-001")
        self.assertEqual(response.status_code, 429)
        self.assertIn("chưa xong", response.json()["detail"])

    def test_stale_running_attempt_is_expired(self) -> None:
        user_id = self.client.get("/api/auth/me", headers=self.headers).json()["id"]
        with SessionLocal() as db:
            db.add(
                LearningAttempt(
                    user_id=user_id,
                    subject="math",
                    grade=10,
                    difficulty="foundation",
                    mode="guided",
                    created_at=datetime.now(UTC) - timedelta(minutes=30),
                )
            )
            db.commit()
        self.assertEqual(self.reason(problem_id="physics-force-001").status_code, 200)
        statuses = sorted(item["status"] for item in self.attempts())
        self.assertEqual(statuses, ["completed", "failed"])

    def test_global_daily_cap(self) -> None:
        self.use_settings(GLOBAL_DAILY_CALL_LIMIT=1)
        with SessionLocal() as db:
            db.add(
                LearningAttempt(
                    user_id=self.client.get("/api/auth/me", headers=self.headers).json()["id"],
                    subject="math",
                    grade=10,
                    difficulty="foundation",
                    mode="guided",
                    status="completed",
                )
            )
            db.commit()
        response = self.reason(problem_id="physics-force-001")
        self.assertEqual(response.status_code, 503)

    def test_busy_server_returns_503(self) -> None:
        original = routes._analysis_slots
        routes._analysis_slots = __import__("threading").BoundedSemaphore(1)
        routes._analysis_slots.acquire()
        try:
            response = self.reason(problem_id="physics-force-001")
        finally:
            routes._analysis_slots = original
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.attempts()[0]["status"], "failed")


class MasteryTests(FlowTestCase):
    def test_only_first_graded_attempt_counts(self) -> None:
        self.reason(problem_id="physics-force-001", student_final_answer="5")
        for _ in range(3):
            self.reason(problem_id="physics-force-001", student_final_answer="2")
        dashboard = self.client.get("/api/me/dashboard", headers=self.headers).json()
        scores = {item["skill"]: item for item in dashboard["mastery"]}
        self.assertTrue(scores)
        for item in scores.values():
            self.assertEqual((item["attempts_count"], item["correct_count"]), (1, 0))
        self.assertEqual(dashboard["checked_attempts"], 4)


class OffTopicTests(FlowTestCase):
    engine_outputs = [json.dumps({"off_topic": True})]

    def test_custom_non_stem_prompt_is_refused(self) -> None:
        response = self.reason(problem="Viết bài văn 2000 chữ về mùa thu")
        self.assertEqual(response.status_code, 422)
        self.assertIn("không phải bài tập", response.json()["detail"])


class SessionSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        seed_problems()

    def register(self, client: TestClient) -> dict:
        email = f"sec-{uuid.uuid4().hex[:8]}@example.com"
        response = client.post(
            "/api/auth/register",
            json={"email": email, "name": "Bảo Mật", "password": "secret-pass-123", "grade": 9},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json() | {"email": email}

    def test_reusing_an_old_refresh_token_revokes_the_sign_in(self) -> None:
        client = TestClient(app)
        session = self.register(client)
        stolen = client.cookies.get("stemlab_refresh")
        refreshed = client.post("/api/auth/refresh")
        self.assertEqual(refreshed.status_code, 200)
        access = refreshed.json()["access_token"]
        # Pretend the rotation happened a while ago, so this is not a parallel tab.
        with SessionLocal() as db:
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.revoked_at.is_not(None))
                .values(revoked_at=datetime.now(UTC) - timedelta(minutes=5))
            )
            db.commit()
        attacker = TestClient(app).post("/api/auth/refresh", headers={"Cookie": f"stemlab_refresh={stolen}"})
        self.assertEqual(attacker.status_code, 401)
        # The legitimate holder's newer token and access token stop working too.
        self.assertEqual(client.post("/api/auth/refresh").status_code, 401)
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access}"})
        self.assertEqual(me.status_code, 401)
        self.assertEqual(session["user"]["email"], session["email"])

    def test_logout_invalidates_the_access_token(self) -> None:
        client = TestClient(app)
        access = self.register(client)["access_token"]
        headers = {"Authorization": f"Bearer {access}"}
        self.assertEqual(client.get("/api/auth/me", headers=headers).status_code, 200)
        self.assertEqual(client.post("/api/auth/logout").status_code, 200)
        self.assertEqual(client.get("/api/auth/me", headers=headers).status_code, 401)

    def test_login_is_rate_limited(self) -> None:
        client = TestClient(app)
        email = self.register(client)["email"]
        codes = [
            client.post("/api/auth/login", json={"email": email, "password": "wrong-pass-1"}).status_code
            for _ in range(11)
        ]
        self.assertEqual(codes[:10], [401] * 10)
        self.assertEqual(codes[10], 429)

    def test_registration_is_rate_limited(self) -> None:
        client = TestClient(app)
        for _ in range(5):
            self.register(client)
        response = client.post(
            "/api/auth/register",
            json={"email": "sixth@example.com", "name": "Sáu", "password": "secret-pass-123", "grade": 9},
        )
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response.headers)

    def test_blank_name_is_rejected(self) -> None:
        response = TestClient(app).post(
            "/api/auth/register",
            json={"email": "blank@example.com", "name": "   ", "password": "secret-pass-123", "grade": 9},
        )
        self.assertEqual(response.status_code, 422)

    def test_health_does_not_expose_deployment_details(self) -> None:
        body = TestClient(app).get("/api/health").json()
        self.assertNotIn("environment", body)
        self.assertNotIn("model_id", body)


class MigrationUrlTests(unittest.TestCase):
    def test_alembic_accepts_percent_encoded_urls(self) -> None:
        # "%25" is an encoded "%", like a password "p%40ss" in a PostgreSQL URL.
        url = f"sqlite:///{Path(tempfile.mkdtemp()) / 'db%25x.sqlite'}"
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=Path(__file__).resolve().parents[1],
            env=os.environ | {"DATABASE_URL": url},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
