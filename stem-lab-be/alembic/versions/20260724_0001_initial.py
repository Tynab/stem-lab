"""Create authentication and learning schema, then seed the problem bank.

The schema is written out explicitly (instead of ``Base.metadata.create_all``) so
that later migrations can change models without altering what this revision does.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "20260724_0001"
down_revision = None
branch_labels = None
depends_on = None

# Frozen copy of the problem bank as it was at this revision. Later edits to
# app/services/problem_bank.py reach databases through `python -m app.scripts.sync_problems`.
SEED_PROBLEMS: list[dict[str, Any]] = [
    {
        "id": "math-cube-001",
        "subject": "math",
        "topic": "Số học",
        "grade": 8,
        "difficulty": "intermediate",
        "title": "Lập phương và ba số liên tiếp",
        "prompt": "Số lập phương dương nhỏ nhất có thể viết thành tổng của ba số nguyên dương liên tiếp là số nào?",
        "skills": ["biểu diễn đại số", "tính chia hết", "số lập phương"],
        "estimated_minutes": 8,
        "expected_answer": "27",
        "verification_method": "numeric",
        "explanation_anchor": "27 = 8 + 9 + 10 và 27 = 3³.",
    },
    {
        "id": "math-sequence-002",
        "subject": "math",
        "topic": "Cấp số cộng",
        "grade": 11,
        "difficulty": "foundation",
        "title": "Tổng cấp số cộng",
        "prompt": "Một cấp số cộng có số hạng đầu bằng 3, công sai bằng 4. Tổng 10 số hạng đầu bằng bao nhiêu?",
        "skills": ["cấp số cộng", "công thức tổng", "thay số"],
        "estimated_minutes": 6,
        "expected_answer": "210",
        "verification_method": "numeric",
        "explanation_anchor": "S₁₀ = 10/2 × [2×3 + 9×4] = 210.",
    },
    {
        "id": "physics-force-001",
        "subject": "physics",
        "topic": "Định luật Newton",
        "grade": 10,
        "difficulty": "foundation",
        "title": "Gia tốc của vật",
        "prompt": "Một lực không đổi 12 N tác dụng lên vật có khối lượng 6 kg trên mặt phẳng không ma sát. Gia tốc "
        "của vật bằng bao nhiêu?",
        "skills": ["định luật II Newton", "đơn vị SI", "biến đổi công thức"],
        "estimated_minutes": 5,
        "expected_answer": "2",
        "verification_method": "numeric",
        "explanation_anchor": "a = F/m = 12/6 = 2 m/s².",
    },
    {
        "id": "physics-energy-002",
        "subject": "physics",
        "topic": "Cơ năng",
        "grade": 10,
        "difficulty": "intermediate",
        "title": "Động năng",
        "prompt": "Một vật có khối lượng 2 kg chuyển động với vận tốc 10 m/s. Động năng của vật bằng bao nhiêu joule?",
        "skills": ["động năng", "lũy thừa", "đơn vị joule"],
        "estimated_minutes": 6,
        "expected_answer": "100",
        "verification_method": "numeric",
        "explanation_anchor": "Wđ = 1/2 × 2 × 10² = 100 J.",
    },
    {
        "id": "chemistry-mole-001",
        "subject": "chemistry",
        "topic": "Mol",
        "grade": 10,
        "difficulty": "foundation",
        "title": "Số mol của nước",
        "prompt": "Có 9 gam nước H₂O. Biết khối lượng mol của H₂O là 18 g/mol. Mẫu nước này có bao nhiêu mol?",
        "skills": ["khái niệm mol", "khối lượng mol", "chia đại lượng"],
        "estimated_minutes": 5,
        "expected_answer": "0.5",
        "verification_method": "numeric",
        "explanation_anchor": "n = m/M = 9/18 = 0,5 mol.",
    },
    {
        "id": "chemistry-balance-002",
        "subject": "chemistry",
        "topic": "Phương trình hóa học",
        "grade": 8,
        "difficulty": "intermediate",
        "title": "Cân bằng phản ứng tạo nước",
        "prompt": "Cân bằng phương trình hóa học: H₂ + O₂ → H₂O.",
        "skills": ["bảo toàn nguyên tố", "hệ số phản ứng", "phương trình hóa học"],
        "estimated_minutes": 7,
        "expected_answer": "2H2+O2->2H2O",
        "verification_method": "chemical_equation",
        "explanation_anchor": "Đặt hệ số 2 trước H₂ và H₂O: 2H₂ + O₂ → 2H₂O.",
    },
]


def upgrade() -> None:
    op.create_table(
        "problems",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("subject", sa.String(length=20), nullable=False),
        sa.Column("topic", sa.String(length=120), nullable=False),
        sa.Column("grade", sa.Integer(), nullable=False),
        sa.Column("difficulty", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("skills", sa.JSON(), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False),
        sa.Column("expected_answer", sa.Text(), nullable=False),
        sa.Column("verification_method", sa.String(length=40), nullable=False),
        sa.Column("explanation_anchor", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_problems_subject"), "problems", ["subject"], unique=False)
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("grade", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)
    op.create_index(op.f("ix_users_role"), "users", ["role"], unique=False)
    op.create_table(
        "learning_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("problem_id", sa.String(length=64), nullable=True),
        sa.Column("custom_problem", sa.Text(), nullable=True),
        sa.Column("subject", sa.String(length=20), nullable=False),
        sa.Column("grade", sa.Integer(), nullable=False),
        sa.Column("difficulty", sa.String(length=20), nullable=False),
        sa.Column("mode", sa.String(length=30), nullable=False),
        sa.Column("student_answer", sa.Text(), nullable=True),
        sa.Column("final_answer", sa.Text(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["problem_id"], ["problems.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_learning_attempts_status"), "learning_attempts", ["status"], unique=False)
    op.create_index(op.f("ix_learning_attempts_subject"), "learning_attempts", ["subject"], unique=False)
    op.create_index(op.f("ix_learning_attempts_user_id"), "learning_attempts", ["user_id"], unique=False)
    op.create_table(
        "learning_streaks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("current_days", sa.Integer(), nullable=False),
        sa.Column("longest_days", sa.Integer(), nullable=False),
        sa.Column("last_activity_date", sa.Date(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_table(
        "mastery_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("subject", sa.String(length=20), nullable=False),
        sa.Column("skill", sa.String(length=120), nullable=False),
        sa.Column("attempts_count", sa.Integer(), nullable=False),
        sa.Column("correct_count", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "subject", "skill", name="uq_mastery_user_subject_skill"),
    )
    op.create_index(op.f("ix_mastery_records_user_id"), "mastery_records", ["user_id"], unique=False)
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_refresh_tokens_token_hash"), "refresh_tokens", ["token_hash"], unique=True)
    op.create_index(op.f("ix_refresh_tokens_user_id"), "refresh_tokens", ["user_id"], unique=False)
    op.create_table(
        "reasoning_results",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("attempt_id", sa.String(length=36), nullable=False),
        sa.Column("model_id", sa.String(length=255), nullable=False),
        sa.Column("execution_mode", sa.String(length=30), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("candidates", sa.JSON(), nullable=False),
        sa.Column("verification", sa.JSON(), nullable=False),
        sa.Column("misconception", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["attempt_id"], ["learning_attempts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("attempt_id"),
    )

    problems = sa.table(
        "problems",
        sa.column("id", sa.String),
        sa.column("subject", sa.String),
        sa.column("topic", sa.String),
        sa.column("grade", sa.Integer),
        sa.column("difficulty", sa.String),
        sa.column("title", sa.String),
        sa.column("prompt", sa.Text),
        sa.column("skills", sa.JSON),
        sa.column("estimated_minutes", sa.Integer),
        sa.column("expected_answer", sa.Text),
        sa.column("verification_method", sa.String),
        sa.column("explanation_anchor", sa.Text),
        sa.column("is_active", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    seeded_at = datetime.now(UTC)
    op.bulk_insert(
        problems,
        [{**item, "is_active": True, "created_at": seeded_at} for item in SEED_PROBLEMS],
    )


def downgrade() -> None:
    for table in (
        "reasoning_results",
        "refresh_tokens",
        "mastery_records",
        "learning_streaks",
        "learning_attempts",
        "users",
        "problems",
    ):
        op.drop_table(table)
