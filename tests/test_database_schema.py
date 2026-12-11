from botpricecheck.database import Base


def test_core_tables_are_registered() -> None:
    expected = {
        "users",
        "products",
        "marketplace_listings",
        "price_observations",
        "subscriptions",
        "check_jobs",
        "notification_events",
    }
    assert expected.issubset(Base.metadata.tables)
