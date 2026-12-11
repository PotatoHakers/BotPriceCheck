from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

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
                user.id, listing.id, target_price
            )
        elif not subscription.is_active:
            subscription.is_active = True
            subscription.target_price = target_price
            subscription.notify_on_drop = target_price is not None
            subscription.last_notified_price = None
            await session.flush()

        if created:
            await jobs.enqueue_listing(listing.id)

        return WatchResult(
            subscription_id=subscription.id,
            listing_id=listing.id,
            title=listing.title,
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
