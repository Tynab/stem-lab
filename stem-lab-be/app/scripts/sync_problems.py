"""Upsert the curated problem bank (app/services/problem_bank.py) into the database.

The code is the source of truth: new problems are added, changed ones updated, and
problems removed from the code are deactivated (kept for attempt history).
Run after migrations: `python -m app.scripts.sync_problems`.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import Problem
from app.services.problem_bank import PROBLEMS

logger = logging.getLogger(__name__)

FIELDS = (
    "subject",
    "topic",
    "grade",
    "difficulty",
    "title",
    "prompt",
    "estimated_minutes",
    "expected_answer",
    "verification_method",
    "explanation_anchor",
)


def sync_problems(db: Session) -> dict[str, int]:
    existing = {problem.id: problem for problem in db.scalars(select(Problem)).all()}
    counts = {"added": 0, "updated": 0, "deactivated": 0}
    for record in PROBLEMS:
        values = {field: getattr(record, field) for field in FIELDS} | {"skills": list(record.skills)}
        problem = existing.pop(record.id, None)
        if problem is None:
            db.add(Problem(id=record.id, is_active=True, **values))
            counts["added"] += 1
            continue
        changed = not problem.is_active or any(getattr(problem, key) != value for key, value in values.items())
        if changed:
            for key, value in values.items():
                setattr(problem, key, value)
            problem.is_active = True
            counts["updated"] += 1
    for problem in existing.values():
        if problem.is_active:
            problem.is_active = False
            counts["deactivated"] += 1
    db.commit()
    return counts


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    with SessionLocal() as db:
        logger.info("Problem bank synced: %s", sync_problems(db))


if __name__ == "__main__":
    main()
