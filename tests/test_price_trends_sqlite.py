from datetime import datetime, timedelta, timezone
from decimal import Decimal

from botpricecheck.database import (
    Base,
    MarketplaceListing,
    PriceObservation,
    Product,
    create_database_engine,
    create_session_factory,
)
from botpricecheck.services import get_price_trends


async def test_price_trends_are_loaded_for_multiple_listings(tmp_path) -> None:
    engine = create_database_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'price-trends.db'}"
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = create_session_factory(engine)
        now = datetime.now(timezone.utc)

        async with sessions() as session, session.begin():
            first_product = Product(title="Phone")
            second_product = Product(title="Headphones")
            session.add_all([first_product, second_product])
            await session.flush()

            first_listing = MarketplaceListing(
                product_id=first_product.id,
                marketplace="onliner",
                url="https://catalog.onliner.by/phone/example",
                title="Phone",
                currency="BYN",
            )
            second_listing = MarketplaceListing(
                product_id=second_product.id,
                marketplace="onliner",
                url="https://catalog.onliner.by/headphones/example",
                title="Headphones",
                currency="BYN",
            )
            session.add_all([first_listing, second_listing])
            await session.flush()

            session.add_all(
                [
                    PriceObservation(
                        listing_id=first_listing.id,
                        price=Decimal("200.00"),
                        currency="BYN",
                        observed_at=now - timedelta(days=3),
                    ),
                    PriceObservation(
                        listing_id=first_listing.id,
                        price=Decimal("150.00"),
                        currency="BYN",
                        observed_at=now - timedelta(hours=12),
                    ),
                    PriceObservation(
                        listing_id=first_listing.id,
                        price=Decimal("100.00"),
                        currency="BYN",
                        observed_at=now - timedelta(hours=1),
                    ),
                    PriceObservation(
                        listing_id=second_listing.id,
                        price=Decimal("50.00"),
                        currency="BYN",
                        observed_at=now - timedelta(hours=2),
                    ),
                ]
            )
            first_id = first_listing.id
            second_id = second_listing.id

        async with sessions() as session:
            trends = await get_price_trends(session, [first_id, second_id])

        daily, weekly = trends[first_id]
        assert daily.summary.startswith("↓ 33.3%")
        assert daily.minimum == Decimal("100.00")
        assert daily.maximum == Decimal("150.00")
        assert weekly.summary.startswith("↓ 50.0%")
        assert weekly.minimum == Decimal("100.00")
        assert weekly.maximum == Decimal("200.00")
        assert trends[second_id][0].summary == "недостаточно замеров"
    finally:
        await engine.dispose()


async def test_price_trends_accept_empty_listing_list(tmp_path) -> None:
    engine = create_database_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'empty-price-trends.db'}"
    )
    try:
        sessions = create_session_factory(engine)
        async with sessions() as session:
            assert await get_price_trends(session, []) == {}
    finally:
        await engine.dispose()
