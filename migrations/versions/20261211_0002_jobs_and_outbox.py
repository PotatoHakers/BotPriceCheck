"""Add durable price check jobs and notification outbox.

Revision ID: 20261211_0002
Revises: 20261211_0001
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0002"
down_revision: str | None = "20261211_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "check_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "listing_id",
            sa.Integer(),
            sa.ForeignKey("marketplace_listings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "scheduled_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed')",
            name="ck_check_jobs_status",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_check_jobs_attempts_non_negative"),
    )
    op.create_index(
        "ix_check_jobs_status_scheduled",
        "check_jobs",
        ["status", "scheduled_at"],
    )

    op.create_table(
        "notification_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "subscription_id",
            sa.Integer(),
            sa.ForeignKey("subscriptions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "price_observation_id",
            sa.Integer(),
            sa.ForeignKey("price_observations.id", ondelete="SET NULL"),
        ),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("dedupe_key", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("dedupe_key", name="uq_notification_events_dedupe_key"),
        sa.CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed')",
            name="ck_notification_events_status",
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="ck_notification_events_attempts_non_negative",
        ),
    )
    op.create_index(
        "ix_notification_events_status_created",
        "notification_events",
        ["status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_notification_events_status_created", table_name="notification_events")
    op.drop_table("notification_events")
    op.drop_index("ix_check_jobs_status_scheduled", table_name="check_jobs")
    op.drop_table("check_jobs")
