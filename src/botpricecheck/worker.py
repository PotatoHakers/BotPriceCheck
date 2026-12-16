import asyncio
import logging

from aiogram import Bot
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from botpricecheck.adapters import (
    AdapterRegistry,
    MarketplaceAccessDenied,
    MarketplaceAdapterError,
    MarketplaceRateLimited,
)
from botpricecheck.database import (
    CheckJob,
    MarketplaceListing,
    NotificationEvent,
    PriceObservation,
    Subscription,
)

logger = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 5
MAX_JOB_ATTEMPTS = 5
BASE_RETRY_SECONDS = 30
CHECK_INTERVAL = timedelta(hours=1)


async def _notify_manual_check(
    bot: Bot | None, telegram_id: int | None, text: str
) -> None:
    if bot is None or telegram_id is None:
        return
    try:
        await bot.send_message(
            chat_id=telegram_id,
            text=text,
            disable_web_page_preview=True,
        )
    except Exception:
        logger.exception("Could not send manual check result to Telegram user %s", telegram_id)


async def claim_due_job(session_factory: async_sessionmaker[AsyncSession]) -> int | None:
    """Atomically claim one due job; SKIP LOCKED allows multiple worker processes."""
    async with session_factory() as session, session.begin():
        now = datetime.now(timezone.utc)
        job = await session.scalar(
            select(CheckJob)
            .where(
                or_(
                    and_(
                        CheckJob.status == "pending",
                        CheckJob.scheduled_at <= now,
                    ),
                    and_(
                        CheckJob.status == "running",
                        CheckJob.started_at <= now - timedelta(minutes=10),
                    ),
                )
            )
            .order_by(CheckJob.scheduled_at, CheckJob.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.status = "running"
        job.started_at = now
        job.attempts += 1
        return job.id


async def process_job(
    session_factory: async_sessionmaker[AsyncSession],
    registry: AdapterRegistry,
    job_id: int,
    *,
    bot: Bot | None = None,
) -> None:
    """Fetch one listing and persist its observation or schedule a bounded retry."""
    async with session_factory() as session:
        job = await session.get(CheckJob, job_id)
        if job is None or job.status != "running":
            return
        listing = await session.get(MarketplaceListing, job.listing_id)
        if listing is None:
            job.status = "failed"
            job.last_error = "Listing no longer exists"
            job.finished_at = datetime.now(timezone.utc)
            await session.commit()
            return
        listing_id = listing.id
        marketplace = listing.marketplace
        url = listing.url
        currency = listing.currency

    try:
        from botpricecheck.domain import Marketplace

        adapter = registry.get(Marketplace(marketplace))
        snapshot = await adapter.fetch_listing(url)
        if (
            snapshot.marketplace.value != marketplace
            or snapshot.url != url
            or snapshot.currency.upper() != currency.upper()
        ):
            raise MarketplaceAdapterError(
                "Provider returned a snapshot that does not match the saved listing"
            )
        async with session_factory() as session, session.begin():
            job = await session.get(CheckJob, job_id)
            listing = await session.get(MarketplaceListing, listing_id)
            if job is None or listing is None:
                return
            observation = PriceObservation(
                listing_id=listing_id,
                price=snapshot.price,
                currency=snapshot.currency.upper(),
                is_available=snapshot.is_available,
            )
            session.add(observation)
            await session.flush()
            listing.title = snapshot.title[:500]
            listing.external_id = snapshot.external_id
            listing.seller_name = snapshot.seller_name
            listing.is_available = snapshot.is_available
            listing.last_checked_at = snapshot.observed_at
            if snapshot.is_available:
                subscriptions = (
                    await session.scalars(
                        select(Subscription).where(
                            Subscription.listing_id == listing_id,
                            Subscription.is_active.is_(True),
                            Subscription.target_price.is_not(None),
                        )
                    )
                ).all()
                for subscription in subscriptions:
                    target_price = subscription.target_price
                    if target_price is None:
                        continue
                    if snapshot.price <= target_price:
                        if (
                            subscription.last_notified_price is None
                            or snapshot.price < subscription.last_notified_price
                        ):
                            session.add(
                                NotificationEvent(
                                    subscription_id=subscription.id,
                                    price_observation_id=observation.id,
                                    event_type="target_price_reached",
                                    dedupe_key=f"target:{subscription.id}:{observation.id}",
                                    status="pending",
                                )
                            )
                            subscription.last_notified_price = snapshot.price
                    else:
                        # Notify again only after the price rises above the target
                        # and subsequently crosses it for a new time.
                        subscription.last_notified_price = None
            requester = job.requested_by_telegram_id
            job.requested_by_telegram_id = None
            job.status = "succeeded"
            job.last_error = None
            job.finished_at = datetime.now(timezone.utc)
            has_active_subscriptions = await session.scalar(
                select(Subscription.id)
                .where(
                    Subscription.listing_id == listing_id,
                    Subscription.is_active.is_(True),
                )
                .limit(1)
            )
            if has_active_subscriptions is not None:
                session.add(
                    CheckJob(
                        listing_id=listing_id,
                        status="pending",
                        scheduled_at=datetime.now(timezone.utc) + CHECK_INTERVAL,
                    )
                )
        await _notify_manual_check(
            bot,
            requester,
            (
                "✅ Проверка товара завершена.\n"
                f"📦 {snapshot.title}\n"
                f"💰 Текущая цена: {snapshot.price:.2f} {snapshot.currency.upper()}\n"
                f"🔗 {url}"
            ),
        )
    except Exception as exc:
        logger.warning("Price check job %s failed: %s", job_id, exc)
        manual_result: tuple[int, str] | None = None
        async with session_factory() as session, session.begin():
            job = await session.get(CheckJob, job_id)
            if job is None:
                return
            job.last_error = str(exc)[:2000]
            job.finished_at = datetime.now(timezone.utc)
            if isinstance(exc, (MarketplaceAccessDenied, MarketplaceRateLimited)):
                if job.requested_by_telegram_id is not None:
                    manual_result = (
                        job.requested_by_telegram_id,
                        "⚠️ Не удалось проверить товар: Ozon показал ограничение доступа "
                        "или проверку безопасности. Цена не обновлена. Автоповтор "
                        "запланирован примерно через час.",
                    )
                    job.requested_by_telegram_id = None
                # Do not keep retrying while the store presents an access challenge.
                job.status = "pending"
                job.last_error = f"ACCESS_RESTRICTED: {str(exc)}"[:2000]
                job.attempts = 0
                job.scheduled_at = datetime.now(timezone.utc) + CHECK_INTERVAL
            elif job.attempts >= MAX_JOB_ATTEMPTS:
                job.status = "failed"
                if job.requested_by_telegram_id is not None:
                    manual_result = (
                        job.requested_by_telegram_id,
                        "❌ Не удалось проверить товар после нескольких попыток. "
                        f"Последняя ошибка: {str(exc)[:400]}",
                    )
                    job.requested_by_telegram_id = None
                has_active_subscriptions = await session.scalar(
                    select(Subscription.id)
                    .where(
                        Subscription.listing_id == job.listing_id,
                        Subscription.is_active.is_(True),
                    )
                    .limit(1)
                )
                if has_active_subscriptions is not None:
                    session.add(
                        CheckJob(
                            listing_id=job.listing_id,
                            status="pending",
                            scheduled_at=datetime.now(timezone.utc) + CHECK_INTERVAL,
                        )
                    )
            else:
                job.status = "pending"
                delay = BASE_RETRY_SECONDS * (2 ** (job.attempts - 1))
                job.scheduled_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
                if job.requested_by_telegram_id is not None:
                    manual_result = (
                        job.requested_by_telegram_id,
                        "⚠️ Ozon не отдал надёжную цену при первой попытке. "
                        f"Причина: {str(exc)[:300]}. Автоматически повторю примерно через {delay} сек.",
                    )
                    job.requested_by_telegram_id = None
        if manual_result is not None:
            await _notify_manual_check(bot, manual_result[0], manual_result[1])


async def run_worker(
    session_factory: async_sessionmaker[AsyncSession],
    registry: AdapterRegistry,
    *,
    bot: Bot | None = None,
    poll_interval: float = POLL_INTERVAL_SECONDS,
) -> None:
    """Continuously consume due jobs until the hosting process is stopped."""
    while True:
        job_id = await claim_due_job(session_factory)
        if job_id is None:
            await asyncio.sleep(poll_interval)
            continue
        await process_job(session_factory, registry, job_id, bot=bot)
