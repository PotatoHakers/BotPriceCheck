"""Add lease timestamps for recovering interrupted workers.

Revision ID: 20261211_0004
Revises: 20261211_0003
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0004"
down_revision: str | None = "20261211_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "notification_events",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_notification_events_status_started",
        "notification_events",
        ["status", "started_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_events_status_started",
        table_name="notification_events",
    )
    op.drop_column("notification_events", "started_at")
