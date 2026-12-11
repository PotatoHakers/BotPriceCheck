"""Initial schema for BotPriceCheck 2.0."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"], unique=True)

    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("brand", sa.String(200)),
        sa.Column("model", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "marketplace_listings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL")),
        sa.Column("marketplace", sa.String(32), nullable=False),
        sa.Column("external_id", sa.String(160)),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("seller_name", sa.String(200)),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("is_available", sa.Boolean()),
        sa.Column("last_checked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("marketplace", "url", name="uq_listing_marketplace_url"),
        sa.CheckConstraint("marketplace IN ('ozon', 'wildberries', 'onliner')", name="ck_listing_marketplace"),
    )
    op.create_index("ix_listing_marketplace_external_id", "marketplace_listings", ["marketplace", "external_id"])

    op.create_table(
        "price_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("listing_id", sa.Integer(), sa.ForeignKey("marketplace_listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("price", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("observed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("source_metadata", sa.JSON()),
        sa.CheckConstraint("price >= 0", name="ck_price_observation_non_negative"),
    )
    op.create_index("ix_price_observations_listing_observed", "price_observations", ["listing_id", "observed_at"])

    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("listing_id", sa.Integer(), sa.ForeignKey("marketplace_listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_price", sa.Numeric(14, 2)),
        sa.Column("notify_on_drop", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_notified_price", sa.Numeric(14, 2)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "listing_id", name="uq_subscription_user_listing"),
        sa.CheckConstraint("target_price IS NULL OR target_price >= 0", name="ck_subscription_target_price_non_negative"),
    )
    op.create_index("ix_subscriptions_active", "subscriptions", ["is_active"])


def downgrade() -> None:
    op.drop_index("ix_subscriptions_active", table_name="subscriptions")
    op.drop_table("subscriptions")
    op.drop_index("ix_price_observations_listing_observed", table_name="price_observations")
    op.drop_table("price_observations")
    op.drop_index("ix_listing_marketplace_external_id", table_name="marketplace_listings")
    op.drop_table("marketplace_listings")
    op.drop_table("products")
    op.drop_index("ix_users_telegram_id", table_name="users")
    op.drop_table("users")
