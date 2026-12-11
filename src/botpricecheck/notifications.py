import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from aiogram import Bot
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from botpricecheck.database import (
    MarketplaceListing,
    NotificationEvent,
    PriceObservation,
    Subscription,
    User,
)

logger = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 3
MAX_DELIVERY_ATTEMPTS = 5
BASE_RETRY_SECONDS = 30


@dataclass(frozen=True, slots=True)
class NotificationPayload:
    event_id: int
    telegram_id: int
    title: str
    url: str
    price: str
    target_price: str
    currency: str


def format_notification(payload: NotificationPayload) -> str:
    return (
        "🔔 Цена достигла целевого значения!\n\n"
        f"Товар: {payload.title}\n"
        f"Текущая цена: {payload.price} {payload.currency}\n"
        f"Твоя цель: {payload.target_price} {payload.currency}\n\n"
        f"{payload.url}"
    )


async def claim_notification(
    session_factory: async_sessionmaker[AsyncSession],
) -> NotificationPayload | None:
    """Claim one due outbox event without blocking other worker processes."""
    async with session_factory() as session, session.begin():
        now = datetime.now(timezone.utc)
        event = await session.scalar(
            select(NotificationEvent)
            .where(
                or_(
                    and_(
                        NotificationEvent.status == "pending",
                        NotificationEvent.retry_at <= now,
                    ),
                    and_(
                        NotificationEvent.status == "sending",
                        NotificationEvent.started_at <= now - timedelta(minutes=5),
                    ),
                )
            )
            .order_by(NotificationEvent.retry_at, NotificationEvent.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if event is None:
            return None

        subscription = await session.get(Subscription, event.subscription_id)
        if subscription is None or not subscription.is_active:
            event.status = "failed"
            event.last_error = "Subscription is no longer active"
            return None

        user = await session.get(User, subscription.user_id)
        listing = await session.get(MarketplaceListing, subscription.listing_id)
        observation = (
            await session.get(PriceObservation, event.price_observation_id)
            if event.price_observation_id is not None
            else None
        )
        if (
            user is None
            or listing is None
            or observation is None
            or subscription.target_price is None
        ):
            event.status = "failed"
            event.last_error = "Notification data is incomplete"
            return None

        event.status = "sending"
        event.started_at = now
        event.attempts += 1
        return NotificationPayload(
            event_id=event.id,
            telegram_id=user.telegram_id,
            title=listing.title,
            url=listing.url,
            price=f"{observation.price:.2f}",
            target_price=f"{subscription.target_price:.2f}",
            currency=observation.currency,
        )


async def deliver_notification(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    payload: NotificationPayload,
) -> None:
    try:
        await bot.send_message(
            chat_id=payload.telegram_id,
            text=format_notification(payload),
            disable_web_page_preview=True,
        )
    except Exception as exc:
        logger.warning("Notification %s delivery failed: %s", payload.event_id, exc)
        async with session_factory() as session, session.begin():
            event = await session.get(NotificationEvent, payload.event_id)
            if event is None:
                return
            event.last_error = str(exc)[:2000]
            if event.attempts >= MAX_DELIVERY_ATTEMPTS:
                event.status = "failed"
            else:
                event.status = "pending"
                event.started_at = None
                delay = BASE_RETRY_SECONDS * (2 ** (event.attempts - 1))
                event.retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
        return

    async with session_factory() as session, session.begin():
        event = await session.get(NotificationEvent, payload.event_id)
        if event is not None:
            event.status = "sent"
            event.started_at = None
            event.last_error = None
            event.delivered_at = datetime.now(timezone.utc)


async def run_notification_worker(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    poll_interval: float = POLL_INTERVAL_SECONDS,
) -> None:
    """Deliver pending outbox events until the application is stopped."""
    while True:
        payload = await claim_notification(session_factory)
        if payload is None:
            await asyncio.sleep(poll_interval)
            continue
        await deliver_notification(bot, session_factory, payload)
