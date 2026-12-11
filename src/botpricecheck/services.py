from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from botpricecheck.database import (
    CheckJob,
    MarketplaceListing,
    PriceObservation,
    Product,
    Subscription,
    User,
)
from botpricecheck.marketplace_urls import ParsedListingUrl


@dataclass(frozen=True, slots=True)
class WatchResult:
    subscription_id: int
    listing_id: int
    title: str
    marketplace: str
    currency: str
    created: bool


async def add_watch(
    session: AsyncSession,
    *,
    telegram_id: int,
    username: str | None,
    parsed_url: ParsedListingUrl,
    target_price: Decimal | None,
) -> WatchResult:
    """Create or reuse a user, listing and subscription in one transaction."""
    async with session.begin():
        user = await session.scalar(
            select(User).where(User.telegram_id == telegram_id)
        )
        if user is None:
            user = User(telegram_id=telegram_id, username=username)
            session.add(user)
            await session.flush()
        elif username and user.username != username:
            user.username = username

        listing = await session.scalar(
            select(MarketplaceListing).where(
                MarketplaceListing.marketplace == parsed_url.marketplace.value,
                MarketplaceListing.url == parsed_url.canonical_url,
            )
        )
        if listing is None:
            product = Product(title=parsed_url.title_hint)
            session.add(product)
            await session.flush()

            listing = MarketplaceListing(
                product_id=product.id,
                marketplace=parsed_url.marketplace.value,
                url=parsed_url.canonical_url,
                title=parsed_url.title_hint,
                currency=parsed_url.currency,
                is_available=None,
            )
            session.add(listing)
            await session.flush()

        subscription = await session.scalar(
            select(Subscription).where(
                Subscription.user_id == user.id,
                Subscription.listing_id == listing.id,
            )
        )
        created = subscription is None
        if subscription is None:
            subscription = Subscription(
                user_id=user.id,
                listing_id=listing.id,
                target_price=target_price,
                notify_on_drop=target_price is not None,
            )
            session.add(subscription)
            await session.flush()
            session.add(CheckJob(listing_id=listing.id, status="pending"))

        return WatchResult(
            subscription_id=subscription.id,
            listing_id=listing.id,
            title=listing.title,
            marketplace=listing.marketplace,
            currency=listing.currency,
            created=created,
        )


async def list_watches(session: AsyncSession, telegram_id: int) -> list[dict[str, Any]]:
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
            Subscription.target_price,
            MarketplaceListing.title,
            MarketplaceListing.marketplace,
            MarketplaceListing.url,
            MarketplaceListing.currency,
            latest_price.label("last_price"),
        )
        .join(User, User.id == Subscription.user_id)
        .join(MarketplaceListing, MarketplaceListing.id == Subscription.listing_id)
        .where(User.telegram_id == telegram_id, Subscription.is_active.is_(True))
        .order_by(Subscription.created_at.desc())
    )
    rows = (await session.execute(statement)).all()
    return [
        {
            "id": row.id,
            "target_price": row.target_price,
            "title": row.title,
            "marketplace": row.marketplace,
            "url": row.url,
            "currency": row.currency,
            "last_price": row.last_price,
        }
        for row in rows
    ]


async def delete_watch(
    session: AsyncSession, *, telegram_id: int, subscription_id: int
) -> bool:
    async with session.begin():
        subscription = await session.scalar(
            select(Subscription)
            .join(User, User.id == Subscription.user_id)
            .where(
                User.telegram_id == telegram_id,
                Subscription.id == subscription_id,
            )
        )
        if subscription is None:
            return False
        subscription.is_active = False
        return True
