from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import Problem
from app.scripts.sync_problems import sync_problems
from app.services.problem_bank import PROBLEMS


def test_sync_adds_updates_and_deactivates() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        assert sync_problems(db) == {"added": len(PROBLEMS), "updated": 0, "deactivated": 0}
        assert sync_problems(db) == {"added": 0, "updated": 0, "deactivated": 0}

        first = db.get(Problem, PROBLEMS[0].id)
        assert first is not None
        first.expected_answer = "wrong"
        db.add(
            Problem(
                id="old-problem",
                subject="math",
                topic="x",
                grade=6,
                difficulty="foundation",
                title="Old",
                prompt="Old",
                skills=[],
                estimated_minutes=1,
                expected_answer="1",
                verification_method="numeric",
                explanation_anchor="",
            )
        )
        db.commit()

        assert sync_problems(db) == {"added": 0, "updated": 1, "deactivated": 1}
        assert db.get(Problem, PROBLEMS[0].id).expected_answer == PROBLEMS[0].expected_answer  # type: ignore[union-attr]
        assert db.get(Problem, "old-problem").is_active is False  # type: ignore[union-attr]
