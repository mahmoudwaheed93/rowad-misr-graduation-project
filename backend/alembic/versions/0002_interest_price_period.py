"""Keep transaction type and price cadence on recorded interests.

Revision ID: 0002_interest_price_period
Revises: 0001_init_tables
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_interest_price_period"
down_revision: str | None = "0001_init_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "interests",
        sa.Column("transaction_type", sa.String(length=16), nullable=False, server_default="unknown"),
    )
    op.add_column(
        "interests",
        sa.Column("price_period", sa.String(length=16), nullable=False, server_default="unknown"),
    )


def downgrade() -> None:
    op.drop_column("interests", "price_period")
    op.drop_column("interests", "transaction_type")
