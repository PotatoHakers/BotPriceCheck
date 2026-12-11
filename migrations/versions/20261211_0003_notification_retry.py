"""Add retry scheduling to the notification outbox.

Revision ID: 20261211_0003
Revises: 20261211_0002
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0003"
down_revision: str | None = "20261211_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "notification_events",
        sa.Column(
            "retry_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_notification_events_status_retry",
        "notification_events",
        ["status", "retry_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_events_status_retry",
        table_name="notification_events",
    )
    op.drop_column("notification_events", "retry_at")
