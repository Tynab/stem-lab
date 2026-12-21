"""End-to-end API flows with a fake OpenAI engine."""

from __future__ import annotations

import json
import unittest
import uuid
from datetime import date
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.api.routes import get_engine
from app.core.config import DEVELOPMENT_SECRET_KEY, Settings, get_settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import LearningStreak, Problem
from app.services.learning import _live_streak, start_of_local_day_utc
from app.services.openai_engine import OpenAIGenerationError
from app.services.problem_bank import PROBLEMS


def answer_json(final_answer: str, confidence: float = 0.6) -> str:
    return json.dumps(
        {
            "concepts": ["định luật II Newton"],
            "solution_steps": [{"title": "Áp dụng", "explanation": "a = F/m", "checkpoint": "Đơn vị?"}],
            "hints": ["Nhớ lại F = ma."],
            "final_answer": final_answer,
            "misconception": None,
            "follow_up_questions": ["Nếu m = 3 kg thì sao?"],
            "confidence": confidence,
        },
        ensure_ascii=False,
    )


class ScriptedEngine:
    def __init__(self, outputs: list[str | Exception]) -> None:
        self.outputs = list(outputs)
        self.calls = 0

    def generate(self, messages: list[dict[str, str]], *, do_sample: bool, seed: int) -> str:
        output = self.outputs[min(self.calls, len(self.outputs) - 1)]
        self.calls += 1
        if isinstance(output, Exception):
            raise output
        return output


def seed_problems() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.get(Problem, PROBLEMS[0].id) is None:
            db.add_all(
                Problem(
                    id=item.id,
                    subject=item.subject,
                    topic=item.topic,
                    grade=item.grade,
                    difficulty=item.difficulty,
                    title=item.title,
                    prompt=item.prompt,
                    skills=list(item.skills),
                    estimated_minutes=item.estimated_minutes,
                    expected_answer=item.expected_answer,
                    verification_method=item.verification_method,
                    explanation_anchor=item.explanation_anchor,
                )
                for item in PROBLEMS
            )
            db.commit()


class FlowTestCase(unittest.TestCase):
    engine_outputs: list[str | Exception] = [answer_json("2 m/s²")]

    @classmethod
    def setUpClass(cls) -> None:
        seed_problems()

    def setUp(self) -> None:
        self.fake = ScriptedEngine(self.engine_outputs)
        app.dependency_overrides[get_engine] = lambda: self.fake
        self.client = TestClient(app)
        self.email = f"student-{uuid.uuid4().hex[:8]}@example.com"
        response = self.client.post(
            "/api/auth/register",
            json={"email": self.email, "name": "Học Sinh", "password": "secret-pass-123", "grade": 10},
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def reason(self, **payload: object):
        body = {"subject": "physics", "grade": 10, "mode": "guided", **payload}
        return self.client.post("/api/reason", json=body, headers=self.headers)

    def attempts(self) -> list[dict]:
        return self.client.get("/api/me/attempts", headers=self.headers).json()


class ReasonFlowTests(FlowTestCase):
    def test_correct_student_answer_updates_mastery(self) -> None:
        response = self.reason(
            problem_id="physics-force-001", student_answer="a = F/m = 12/6", student_final_answer="2"
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["verification"]["passed"])
        self.assertIs(body["student_verified"], True)
        # One guided sample: confidence is the model's own, not a 100% "consensus".
        self.assertAlmostEqual(body["confidence"], 0.6)

        dashboard = self.client.get("/api/me/dashboard", headers=self.headers).json()
        self.assertEqual(dashboard["total_attempts"], 1)
        self.assertEqual(dashboard["checked_attempts"], 1)
        self.assertEqual(dashboard["correct_attempts"], 1)
        self.assertEqual(dashboard["current_streak"], 1)
        self.assertEqual(dashboard["used_today"], 1)
        self.assertEqual(dashboard["mastery_score"], 100.0)
        self.assertEqual({item["skill"] for item in dashboard["mastery"]}, set(PROBLEMS[2].skills))

        history = self.attempts()
        self.assertEqual(history[0]["problem_title"], "Gia tốc của vật")
        self.assertIs(history[0]["student_verified"], True)

    def test_wrong_student_answer_counts_against_mastery(self) -> None:
        response = self.reason(problem_id="physics-force-001", student_final_answer="72")
        self.assertIs(response.json()["student_verified"], False)
        self.assertIn("chưa đúng", response.json()["student_feedback"])
        dashboard = self.client.get("/api/me/dashboard", headers=self.headers).json()
        self.assertEqual(dashboard["correct_attempts"], 0)
        self.assertEqual(dashboard["mastery_score"], 0.0)

    def test_asking_without_an_answer_does_not_change_mastery(self) -> None:
        self.assertEqual(self.reason(problem_id="physics-force-001").status_code, 200)
        long_work = "Gọi gia tốc là a. Theo định luật 2: F = m a nên a = 12 / 6 = 2"
        response = self.reason(problem_id="physics-force-001", student_answer=long_work)
        # Only the final-answer field is graded; the work box is context for the tutor.
        self.assertIsNone(response.json()["student_verified"])
        self.assertIn("đáp án cuối", response.json()["student_feedback"])
        dashboard = self.client.get("/api/me/dashboard", headers=self.headers).json()
        self.assertEqual(dashboard["total_attempts"], 2)
        self.assertEqual(dashboard["mastery"], [])

    def test_short_work_text_is_not_graded(self) -> None:
        response = self.reason(problem_id="physics-force-001", student_answer="Em chưa biết làm")
        self.assertIsNone(response.json()["student_verified"])
        dashboard = self.client.get("/api/me/dashboard", headers=self.headers).json()
        self.assertEqual(dashboard["checked_attempts"], 0)

    def test_custom_problem_is_not_scored(self) -> None:
        response = self.reason(problem="Tính 1 + 1", student_final_answer="2")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["student_verified"])
        dashboard = self.client.get("/api/me/dashboard", headers=self.headers).json()
        self.assertEqual(dashboard["mastery"], [])
        self.assertEqual(self.attempts()[0]["problem_title"], "Tính 1 + 1")

    def test_unknown_problem_is_404_and_creates_no_attempt(self) -> None:
        response = self.reason(problem_id="does-not-exist", problem="x")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.attempts(), [])
        self.assertEqual(self.fake.calls, 0)

    def test_daily_limit(self) -> None:
        app.dependency_overrides[get_settings] = lambda: Settings(
            _env_file=None, OPENAI_API_KEY="test", REASON_DAILY_LIMIT=1
        )
        try:
            self.assertEqual(self.reason(problem_id="physics-force-001").status_code, 200)
            blocked = self.reason(problem_id="physics-force-001")
            self.assertEqual(blocked.status_code, 429)
            self.assertIn("1 lượt", blocked.json()["detail"])
        finally:
            app.dependency_overrides.pop(get_settings, None)


class FailingEngineTests(FlowTestCase):
    engine_outputs = [OpenAIGenerationError("Không gọi được mô hình AI. Vui lòng thử lại sau.")]

    def test_engine_error_is_reported_without_internals(self) -> None:
        response = self.reason(problem_id="physics-force-001")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["detail"], "Không gọi được mô hình AI. Vui lòng thử lại sau.")
        self.assertEqual(self.attempts()[0]["status"], "failed")


class GarbageEngineTests(FlowTestCase):
    engine_outputs = ["not json at all"]

    def test_unparseable_output_is_a_clean_502(self) -> None:
        response = self.reason(problem_id="physics-force-001")
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("Expecting", response.json()["detail"])


class PartialSelfConsistencyTests(FlowTestCase):
    engine_outputs = [answer_json("2"), "broken", answer_json("2"), answer_json("3")]

    def test_one_bad_sample_is_skipped(self) -> None:
        response = self.reason(problem_id="physics-force-001", mode="self_consistency", samples=3)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(len(body["candidates"]), 2)
        self.assertEqual(body["final_answer"], "2")
        self.assertEqual(self.fake.calls, 3)


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        seed_problems()

    def setUp(self) -> None:
        self.client = TestClient(app)
        self.email = f"session-{uuid.uuid4().hex[:8]}@example.com"
        self.client.post(
            "/api/auth/register",
            json={"email": self.email, "name": "Phiên", "password": "secret-pass-123", "grade": 9},
        )

    def test_stale_refresh_token_keeps_newer_cookie(self) -> None:
        old_cookie = self.client.cookies.get("stemlab_refresh")
        self.assertEqual(self.client.post("/api/auth/refresh").status_code, 200)
        response = TestClient(app).post("/api/auth/refresh", headers={"Cookie": f"stemlab_refresh={old_cookie}"})
        self.assertEqual(response.json()["detail"], "Phiên đăng nhập vừa được làm mới.")
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("set-cookie", response.headers)

    def test_unknown_refresh_token_clears_cookie(self) -> None:
        response = TestClient(app).post("/api/auth/refresh", headers={"Cookie": "stemlab_refresh=nope"})
        self.assertEqual(response.json()["detail"], "Phiên đăng nhập đã hết hạn.")
        self.assertEqual(response.status_code, 401)
        self.assertIn("stemlab_refresh=", response.headers.get("set-cookie", ""))

    def test_login_logout_and_wrong_password(self) -> None:
        self.assertEqual(
            self.client.post("/api/auth/login", json={"email": self.email, "password": "wrong-pass-1"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"}).status_code,
            401,
        )
        login = self.client.post("/api/auth/login", json={"email": self.email.upper(), "password": "secret-pass-123"})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/refresh").status_code, 401)

    def test_duplicate_email(self) -> None:
        response = self.client.post(
            "/api/auth/register",
            json={"email": self.email, "name": "Lặp", "password": "secret-pass-123", "grade": 9},
        )
        self.assertEqual(response.status_code, 409)


class StreakTests(unittest.TestCase):
    def test_streak_resets_after_a_missed_day(self) -> None:
        today = date(2026, 12, 21)
        streak = LearningStreak(user_id="u", current_days=4, longest_days=4, last_activity_date=date(2026, 12, 20))
        self.assertEqual(_live_streak(streak, today), 4)
        streak.last_activity_date = date(2026, 12, 19)
        self.assertEqual(_live_streak(streak, today), 0)

    def test_local_day_starts_at_local_midnight(self) -> None:
        start = start_of_local_day_utc(ZoneInfo("Asia/Ho_Chi_Minh"))
        self.assertEqual(start.utcoffset().total_seconds(), 0)  # type: ignore[union-attr]
        self.assertEqual(start.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).hour, 0)


class SettingsTests(unittest.TestCase):
    def test_placeholder_secret_rejected_in_production(self) -> None:
        with self.assertRaises(ValueError):
            Settings(_env_file=None, ENVIRONMENT="production", SECRET_KEY=DEVELOPMENT_SECRET_KEY)
        Settings(_env_file=None, ENVIRONMENT="production", SECRET_KEY="k" * 40)

    def test_samesite_none_needs_secure_cookie(self) -> None:
        with self.assertRaises(ValueError):
            Settings(_env_file=None, COOKIE_SAMESITE="none")


if __name__ == "__main__":
    unittest.main()
