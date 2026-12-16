from decimal import Decimal

import pytest

from botpricecheck.bot import _format_price, _looks_like_ozon_url, _parse_target_price


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("15000", Decimal("15000")),
        ("15000,50", Decimal("15000.50")),
        ("off", None),
        ("-", None),
    ],
)
def test_parse_target_price(raw: str, expected: Decimal | None) -> None:
    assert _parse_target_price(raw) == expected


@pytest.mark.parametrize("raw", ["0", "-1", "NaN", "infinity", "abc"])
def test_parse_target_price_rejects_invalid_values(raw: str) -> None:
    with pytest.raises(ValueError):
        _parse_target_price(raw)


def test_format_price_uses_grouping() -> None:
    assert _format_price(Decimal("12345.60"), "RUB") == "12 345.60 RUB"


def test_format_price_handles_missing_observation() -> None:
    assert _format_price(None, "BYN") == "пока нет замеров"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://www.ozon.ru/product/1/", True),
        ("ozon.ru/t/abc123", True),
        ("https://shop.ozon.kz/product/1", True),
        ("https://wildberries.ru/catalog/1", False),
        ("https://example.com/product/1", False),
    ],
)
def test_detect_direct_ozon_link(raw: str, expected: bool) -> None:
    assert _looks_like_ozon_url(raw) is expected
