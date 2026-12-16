"""Track Telegram users who request an immediate price check.

Revision ID: 20261216_0006
Revises: 20261211_0005
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261216_0006"
down_revision: str | None = "20261211_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "check_jobs",
        sa.Column("requested_by_telegram_id", sa.BigInteger(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("check_jobs", "requested_by_telegram_id")
