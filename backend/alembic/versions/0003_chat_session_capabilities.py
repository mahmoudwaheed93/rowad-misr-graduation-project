"""Bind chat checkpoints to a session generation and guest capability.

Revision ID: 0003_chat_session_capabilities
Revises: 0002_interest_price_period
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_chat_session_capabilities"
down_revision: str | None = "0002_interest_price_period"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("checkpoint_id", sa.String(length=64), nullable=True))
    op.add_column("chat_sessions", sa.Column("session_secret_hash", sa.String(length=64), nullable=True))
    # Preserve existing authenticated checkpoint histories; new sessions receive a fresh generation ID.
    op.execute("UPDATE chat_sessions SET checkpoint_id = id WHERE checkpoint_id IS NULL")
    if op.get_bind().dialect.name == "sqlite":
        # Rebuilding this parent table with SQLite batch mode can cascade-delete chat_messages.
        # The application and ORM enforce a value for every new session on SQLite.
        op.create_index("uq_chat_sessions_checkpoint_id", "chat_sessions", ["checkpoint_id"], unique=True)
    else:
        op.alter_column(
            "chat_sessions",
            "checkpoint_id",
            existing_type=sa.String(length=64),
            nullable=False,
        )
        op.create_index("uq_chat_sessions_checkpoint_id", "chat_sessions", ["checkpoint_id"], unique=True)


def downgrade() -> None:
    active_sessions = op.get_bind().execute(
        sa.text("SELECT 1 FROM chat_sessions WHERE checkpoint_id IS NOT NULL AND checkpoint_id <> id LIMIT 1")
    ).first()
    if active_sessions is not None:
        raise RuntimeError(
            "Cannot downgrade while sessions use rotated checkpoint IDs. Delete those sessions first "
            "so their LangGraph checkpoints are removed before rolling back."
        )
    op.drop_index("uq_chat_sessions_checkpoint_id", table_name="chat_sessions")
    op.drop_column("chat_sessions", "session_secret_hash")
    op.drop_column("chat_sessions", "checkpoint_id")
