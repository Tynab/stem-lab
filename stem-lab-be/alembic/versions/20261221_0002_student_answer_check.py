"""Store the student's final answer and whether it matched the answer key.

Revision ID: 20261221_0002
Revises: 20260724_0001
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261221_0002"
down_revision = "20260724_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("learning_attempts") as batch:
        batch.add_column(sa.Column("student_final_answer", sa.Text(), nullable=True))
        batch.add_column(sa.Column("student_verified", sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("learning_attempts") as batch:
        batch.drop_column("student_verified")
        batch.drop_column("student_final_answer")
