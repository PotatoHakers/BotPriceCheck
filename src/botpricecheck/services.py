from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from botpricecheck.database import PriceObservation, Subscription, User
from botpricecheck.marketplace_urls import ParsedListingUrl
from botpricecheck.repositories import (
    CheckJobRepository,
    ListingRepository,
    SubscriptionRepository,
    UserRepository,
)


@dataclass(frozen=True, slots=True)
class WatchResult:
    subscription_id: int
    listing_id: int
    title: str
    marketplace: str
    currency: str
    created: bool


@dataclass(frozen=True, slots=True)
class PriceTrend:
    summary: str
    minimum: Decimal | None
    maximum: Decimal | None


async def add_watch(
    session: AsyncSession,
    *,
    telegram_id: int,
    username: str | None,
    parsed_url: ParsedListingUrl,
    target_price: Decimal | None,
    display_name: str | None = None,
) -> WatchResult:
    """Create or reuse a user, listing and subscription in one transaction."""
    async with session.begin():
        users = UserRepository(session)
        listings = ListingRepository(session)
        subscriptions = SubscriptionRepository(session)
        jobs = CheckJobRepository(session)

        user = await users.get_by_telegram_id(telegram_id)
        if user is None:
            user = await users.create(telegram_id, username)
        elif username and user.username != username:
            user.username = username

        listing = await listings.get_by_marketplace_url(
            parsed_url.marketplace.value,
            parsed_url.canonical_url,
        )
        if listing is None:
            listing = await listings.create(
                product_title=parsed_url.title_hint,
                marketplace=parsed_url.marketplace.value,
                url=parsed_url.canonical_url,
                currency=parsed_url.currency,
            )

        subscription = await subscriptions.get_for_user_listing(user.id, listing.id)
        created = subscription is None or not subscription.is_active
        if subscription is None:
            subscription = await subscriptions.create(
                user.id, listing.id, target_price, display_name
            )
        elif not subscription.is_active:
            subscription.is_active = True
            subscription.target_price = target_price
            subscription.notify_on_drop = target_price is not None
            subscription.last_notified_price = None
            subscription.display_name = display_name
            await session.flush()

        if created:
            await jobs.enqueue_listing(listing.id)

        return WatchResult(
            subscription_id=subscription.id,
            listing_id=listing.id,
            title=display_name or subscription.display_name or listing.title,
            marketplace=listing.marketplace,
            currency=listing.currency,
            created=created,
        )


async def list_watches(session: AsyncSession, telegram_id: int) -> list[dict[str, Any]]:
    return await SubscriptionRepository(session).list_active_for_telegram_user(
        telegram_id
    )


async def delete_watch(
    session: AsyncSession, *, telegram_id: int, subscription_id: int
) -> bool:
    async with session.begin():
        return await SubscriptionRepository(session).deactivate_for_telegram_user(
            telegram_id, subscription_id
        )


async def update_watch_target(
    session: AsyncSession,
    *,
    telegram_id: int,
    subscription_id: int,
    target_price: Decimal | None,
) -> bool:
    async with session.begin():
        subscription = await session.scalar(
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
        subscription.target_price = target_price
        subscription.notify_on_drop = target_price is not None
        subscription.last_notified_price = None
        await session.flush()
        return True


async def request_price_check(
    session: AsyncSession,
    *,
    telegram_id: int,
    subscription_id: int | None = None,
) -> int:
    """Queue a check for all active watches or one owned subscription."""
    async with session.begin():
        statement = (
            select(Subscription.listing_id)
            .join(User, User.id == Subscription.user_id)
            .where(
                User.telegram_id == telegram_id,
                Subscription.is_active.is_(True),
            )
        )
        if subscription_id is not None:
            statement = statement.where(Subscription.id == subscription_id)

        listing_ids = list((await session.scalars(statement)).all())
        jobs = CheckJobRepository(session)
        for listing_id in listing_ids:
            await jobs.enqueue_listing(listing_id)
        return len(listing_ids)


async def get_price_trend(
    session: AsyncSession,
    listing_id: int,
    *,
    period: timedelta,
) -> PriceTrend:
    since = datetime.now(timezone.utc) - period
    rows = (
        await session.execute(
            select(PriceObservation.price, PriceObservation.observed_at)
            .where(
                PriceObservation.listing_id == listing_id,
                PriceObservation.observed_at >= since,
            )
            .order_by(PriceObservation.observed_at, PriceObservation.id)
        )
    ).all()
    if len(rows) < 2:
        return PriceTrend("недостаточно замеров", None, None)

    prices = [row.price for row in rows]
    start_price, end_price = prices[0], prices[-1]
    difference = end_price - start_price
    percent = (difference / start_price * 100) if start_price else Decimal("0")
    if end_price < start_price:
        direction = f"↓ {abs(percent):.1f}%"
    elif end_price > start_price:
        direction = f"↑ {percent:.1f}%"
    else:
        direction = "без изменений"

    return PriceTrend(
        f"{direction} · мин. {min(prices):.2f} · макс. {max(prices):.2f}",
        min(prices),
        max(prices),
    )


async def list_user_ids_with_watches(session: AsyncSession) -> list[int]:
    return list(
        (
            await session.scalars(
                select(User.telegram_id)
                .join(Subscription, Subscription.user_id == User.id)
                .where(Subscription.is_active.is_(True))
                .distinct()
            )
        ).all()
    )
