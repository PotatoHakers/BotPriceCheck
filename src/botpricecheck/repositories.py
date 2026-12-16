from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from botpricecheck.database import (
    CheckJob,
    MarketplaceListing,
    PriceObservation,
    Product,
    Subscription,
    User,
)


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        return await self.session.scalar(
            select(User).where(User.telegram_id == telegram_id)
        )

    async def create(self, telegram_id: int, username: str | None) -> User:
        user = User(telegram_id=telegram_id, username=username)
        self.session.add(user)
        await self.session.flush()
        return user


class ListingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_marketplace_url(
        self, marketplace: str, url: str
    ) -> MarketplaceListing | None:
        return await self.session.scalar(
            select(MarketplaceListing).where(
                MarketplaceListing.marketplace == marketplace,
                MarketplaceListing.url == url,
            )
        )

    async def create(
        self,
        *,
        product_title: str,
        marketplace: str,
        url: str,
        currency: str,
    ) -> MarketplaceListing:
        product = Product(title=product_title)
        self.session.add(product)
        await self.session.flush()

        listing = MarketplaceListing(
            product_id=product.id,
            marketplace=marketplace,
            url=url,
            title=product_title,
            currency=currency,
            is_available=None,
        )
        self.session.add(listing)
        await self.session.flush()
        return listing


class SubscriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_for_user_listing(
        self, user_id: int, listing_id: int
    ) -> Subscription | None:
        return await self.session.scalar(
            select(Subscription).where(
                Subscription.user_id == user_id,
                Subscription.listing_id == listing_id,
            )
        )

    async def create(
        self, user_id: int, listing_id: int, target_price, display_name: str | None = None
    ) -> Subscription:
        subscription = Subscription(
            user_id=user_id,
            listing_id=listing_id,
            target_price=target_price,
            display_name=display_name,
            notify_on_drop=target_price is not None,
        )
        self.session.add(subscription)
        await self.session.flush()
        return subscription

    async def list_active_for_telegram_user(
        self, telegram_id: int
    ) -> list[dict[str, Any]]:
        latest_price = (
            select(PriceObservation.price)
            .where(PriceObservation.listing_id == MarketplaceListing.id)
            .order_by(PriceObservation.observed_at.desc(), PriceObservation.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        statement = (
            select(
                Subscription.id,
                MarketplaceListing.id.label("listing_id"),
                Subscription.target_price,
                func.coalesce(Subscription.display_name, MarketplaceListing.title).label("title"),
                MarketplaceListing.marketplace,
                MarketplaceListing.url,
                MarketplaceListing.currency,
                latest_price.label("last_price"),
            )
            .join(User, User.id == Subscription.user_id)
            .join(MarketplaceListing, MarketplaceListing.id == Subscription.listing_id)
            .where(
                User.telegram_id == telegram_id,
                Subscription.is_active.is_(True),
            )
            .order_by(Subscription.created_at.desc())
        )
        rows = (await self.session.execute(statement)).all()
        return [
            {
                "id": row.id,
                "listing_id": row.listing_id,
                "target_price": row.target_price,
                "title": row.title,
                "marketplace": row.marketplace,
                "url": row.url,
                "currency": row.currency,
                "last_price": row.last_price,
            }
            for row in rows
        ]

    async def deactivate_for_telegram_user(
        self, telegram_id: int, subscription_id: int
    ) -> bool:
        subscription = await self.session.scalar(
            select(Subscription)
            .join(User, User.id == Subscription.user_id)
            .where(
                User.telegram_id == telegram_id,
                Subscription.id == subscription_id,
                Subscription.is_active.is_(True),
            )
        )
        if subscription is None:
            return False
        subscription.is_active = False
        await self.session.flush()
        return True


class CheckJobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def enqueue_listing(
        self, listing_id: int, *, requested_by_telegram_id: int | None = None
    ) -> tuple[CheckJob, bool]:
        existing = await self.session.scalar(
            select(CheckJob).where(
                CheckJob.listing_id == listing_id,
                CheckJob.status.in_(("pending", "running")),
            )
        )
        if existing is not None:
            now = datetime.now(timezone.utc)
            access_restricted = (existing.last_error or "").startswith("ACCESS_RESTRICTED:")
            if existing.status == "pending" and access_restricted:
                scheduled_at = existing.scheduled_at
                if scheduled_at.tzinfo is None:
                    scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
                if scheduled_at > now:
                    return existing, True
                existing.last_error = None
                existing.attempts = 0

            if requested_by_telegram_id is not None:
                existing.requested_by_telegram_id = requested_by_telegram_id
            if existing.status == "pending":
                existing.scheduled_at = now
                await self.session.flush()
            return existing, False

        job = CheckJob(
            listing_id=listing_id,
            status="pending",
            requested_by_telegram_id=requested_by_telegram_id,
        )
        self.session.add(job)
        await self.session.flush()
        return job, False
