from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from botpricecheck.adapters import AdapterRegistry, MarketplaceAccessDenied
from botpricecheck.database import (
    Base,
    CheckJob,
    MarketplaceListing,
    NotificationEvent,
    PriceObservation,
    Product,
    Subscription,
    User,
    create_database_engine,
    create_session_factory,
)
from botpricecheck.domain import ListingSnapshot, Marketplace
from botpricecheck.worker import process_job


class FakeAdapter:
    marketplace = Marketplace.ONLINER

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def can_handle(self, url: str) -> bool:
        return "onliner.by" in url

    async def fetch_listing(self, url: str) -> ListingSnapshot:
        if self.error:
            raise self.error
        return self.result


async def make_job(tmp_path, *, target_price=Decimal("120.00")):
    engine = create_database_engine(f"sqlite+aiosqlite:///{tmp_path / 'worker.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = create_session_factory(engine)

    async with sessions() as session, session.begin():
        user = User(telegram_id=123456789, username="tester")
        product = Product(title="Test product")
        session.add_all([user, product])
        await session.flush()
        listing = MarketplaceListing(
            product_id=product.id,
            marketplace="onliner",
            url="https://catalog.onliner.by/product/example",
            title="Test product",
            currency="BYN",
        )
        session.add(listing)
        await session.flush()
        subscription = Subscription(
            user_id=user.id,
            listing_id=listing.id,
            target_price=target_price,
            is_active=True,
        )
        job = CheckJob(
            listing_id=listing.id,
            status="running",
            attempts=1,
            started_at=datetime.now(timezone.utc),
        )
        session.add_all([subscription, job])
        await session.flush()
        job_id = job.id

    return engine, sessions, job_id


@pytest.mark.asyncio
async def test_worker_saves_price_queues_alert_and_next_check(tmp_path) -> None:
    engine, sessions, job_id = await make_job(tmp_path)
    registry = AdapterRegistry()
    registry.register(
        FakeAdapter(
            result=ListingSnapshot(
                marketplace=Marketplace.ONLINER,
                url="https://catalog.onliner.by/product/example",
                title="Test product",
                price=Decimal("99.90"),
                currency="BYN",
            )
        )
    )
    try:
        await process_job(sessions, registry, job_id)

        async with sessions() as session:
            observation = await session.scalar(select(PriceObservation))
            event = await session.scalar(select(NotificationEvent))
            jobs = (await session.scalars(select(CheckJob).order_by(CheckJob.id))).all()
            subscription = await session.scalar(select(Subscription))

        assert observation is not None
        assert observation.price == Decimal("99.90")
        assert event is not None
        assert event.status == "pending"
        assert subscription.last_notified_price == Decimal("99.90")
        assert len(jobs) == 2
        assert jobs[0].status == "succeeded"
        assert jobs[1].status == "pending"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_worker_pauses_on_access_challenge_without_rapid_retries(tmp_path) -> None:
    engine, sessions, job_id = await make_job(tmp_path)
    registry = AdapterRegistry()
    registry.register(FakeAdapter(error=MarketplaceAccessDenied("security challenge")))
    try:
        await process_job(sessions, registry, job_id)
        async with sessions() as session:
            job = await session.get(CheckJob, job_id)

        assert job.status == "pending"
        assert job.attempts == 0
        assert (job.last_error or "").startswith("ACCESS_RESTRICTED:")
        assert job.scheduled_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)
    finally:
        await engine.dispose()
