from datetime import datetime, timezone
from decimal import Decimal

import pytest

from botpricecheck.domain import ListingSnapshot, Marketplace


def make_snapshot(**overrides) -> ListingSnapshot:
    values = {
        "marketplace": Marketplace.OZON,
        "url": "https://www.ozon.ru/product/example-123/",
        "title": "Example product",
        "price": Decimal("12.50"),
        "currency": "RUB",
        "observed_at": datetime.now(timezone.utc),
    }
    values.update(overrides)
    return ListingSnapshot(**values)


def test_valid_snapshot() -> None:
    result = make_snapshot()
    assert result.price == Decimal("12.50")
    assert result.marketplace is Marketplace.OZON


@pytest.mark.parametrize(
    "overrides",
    [
        {"url": "javascript:alert(1)"},
        {"title": " "},
        {"price": Decimal("-1")},
        {"price": Decimal("NaN")},
        {"currency": "US"},
        {"observed_at": datetime(2026, 1, 1)},
    ],
)
def test_invalid_snapshot(overrides: dict) -> None:
    with pytest.raises(ValueError):
        make_snapshot(**overrides)
