from decimal import Decimal

from sqlalchemy import select

from botpricecheck.database import Base, CheckJob, create_database_engine, create_session_factory
from botpricecheck.marketplace_urls import parse_listing_url
from botpricecheck.services import (
    add_watch,
    delete_watch,
    list_watches,
    request_price_check,
    update_watch_target,
)


async def test_watch_lifecycle_uses_local_sqlite(tmp_path) -> None:
    database_file = tmp_path / "watch-lifecycle.db"
    engine = create_database_engine(f"sqlite+aiosqlite:///{database_file}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = create_session_factory(engine)

        async with sessions() as session:
            result = await add_watch(
                session,
                telegram_id=987654321,
                username="tester",
                parsed_url=parse_listing_url(
                    "https://www.ozon.ru/product/example-123/"
                ),
                target_price=Decimal("1200.00"),
                display_name="My phone",
            )

        assert result.created is True
        assert result.title == "My phone"

        async with sessions() as session:
            initial_job = await session.scalar(select(CheckJob))
            assert initial_job is not None
            assert initial_job.requested_by_telegram_id == 987654321

        async with sessions() as session:
            watches = await list_watches(session, 987654321)
            assert len(watches) == 1
            assert watches[0]["title"] == "My phone"
            assert watches[0]["target_price"] == Decimal("1200.00")

        async with sessions() as session:
            queued = await request_price_check(session, telegram_id=987654321)
            assert queued.queued == 1
            assert queued.deferred == 0

        async with sessions() as session:
            job = await session.scalar(select(CheckJob))
            assert job is not None
            assert job.status == "pending"
            assert job.requested_by_telegram_id == 987654321

        async with sessions() as session:
            changed = await update_watch_target(
                session,
                telegram_id=987654321,
                subscription_id=result.subscription_id,
                target_price=Decimal("999.00"),
            )
            assert changed is True

        async with sessions() as session:
            deleted = await delete_watch(
                session,
                telegram_id=987654321,
                subscription_id=result.subscription_id,
            )
            assert deleted is True

        async with sessions() as session:
            watches = await list_watches(session, 987654321)
            assert watches == []

        async with sessions() as session:
            restored = await add_watch(
                session,
                telegram_id=987654321,
                username="tester",
                parsed_url=parse_listing_url(
                    "https://www.ozon.ru/product/example-123/"
                ),
                target_price=Decimal("950.00"),
                display_name="My phone again",
            )
            assert restored.created is True
            assert restored.subscription_id == result.subscription_id
            assert restored.title == "My phone again"
    finally:
        await engine.dispose()


async def test_manual_check_reports_ozon_access_cooldown(tmp_path) -> None:
    from datetime import datetime, timedelta, timezone

    database_file = tmp_path / "check-cooldown.db"
    engine = create_database_engine(f"sqlite+aiosqlite:///{database_file}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = create_session_factory(engine)
        async with sessions() as session:
            await add_watch(
                session,
                telegram_id=111222333,
                username="tester",
                parsed_url=parse_listing_url("https://www.ozon.ru/product/example-123/"),
                target_price=None,
            )
        async with sessions() as session, session.begin():
            job = await session.scalar(select(CheckJob))
            assert job is not None
            # Model an already scheduled automatic cooldown job, not the first
            # check that was just requested by add_watch().
            job.requested_by_telegram_id = None
            job.last_error = "ACCESS_RESTRICTED: Ozon security check"
            job.scheduled_at = datetime.now(timezone.utc) + timedelta(minutes=45)
        async with sessions() as session:
            request = await request_price_check(session, telegram_id=111222333)
        assert request.queued == 0
        assert request.deferred == 1
        async with sessions() as session:
            job = await session.scalar(select(CheckJob))
            assert job is not None
            assert job.requested_by_telegram_id is None
            assert job.last_error.startswith("ACCESS_RESTRICTED:")
    finally:
        await engine.dispose()
