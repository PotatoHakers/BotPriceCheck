"""Add a per-user display name to a product subscription.

Revision ID: 20261211_0005
Revises: 20261211_0004
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0005"
down_revision: str | None = "20261211_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("subscriptions", sa.Column("display_name", sa.String(500)))


def downgrade() -> None:
    op.drop_column("subscriptions", "display_name")
