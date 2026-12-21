"""Token families and versions for sessions; model-call cost per attempt.

Revision ID: 20261222_0003
Revises: 20261221_0002
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261222_0003"
down_revision = "20261221_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("token_version", sa.Integer(), server_default="0", nullable=False))
    with op.batch_alter_table("refresh_tokens") as batch:
        batch.add_column(sa.Column("family_id", sa.String(length=36), nullable=True))
    # Existing tokens each start their own family.
    op.execute("UPDATE refresh_tokens SET family_id = id WHERE family_id IS NULL")
    with op.batch_alter_table("refresh_tokens") as batch:
        batch.alter_column("family_id", existing_type=sa.String(length=36), nullable=False)
        batch.create_index(batch.f("ix_refresh_tokens_family_id"), ["family_id"], unique=False)
    with op.batch_alter_table("learning_attempts") as batch:
        batch.add_column(sa.Column("model_calls", sa.Integer(), server_default="1", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("learning_attempts") as batch:
        batch.drop_column("model_calls")
    with op.batch_alter_table("refresh_tokens") as batch:
        batch.drop_index(batch.f("ix_refresh_tokens_family_id"))
        batch.drop_column("family_id")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("token_version")
