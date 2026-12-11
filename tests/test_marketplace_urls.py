import pytest

from botpricecheck.domain import Marketplace
from botpricecheck.marketplace_urls import parse_listing_url


@pytest.mark.parametrize(
    ("url", "marketplace", "currency"),
    [
        ("https://www.ozon.ru/product/example-123/", Marketplace.OZON, "RUB"),
        ("https://www.wildberries.ru/catalog/123/detail.aspx", Marketplace.WILDBERRIES, "RUB"),
        ("https://catalog.onliner.by/smartphone/example", Marketplace.ONLINER, "BYN"),
    ],
)
def test_parse_supported_marketplace_url(url, marketplace, currency) -> None:
    parsed = parse_listing_url(url)
    assert parsed.marketplace is marketplace
    assert parsed.currency == currency


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://www.ozon.ru/product/example",
        "https://example.com/product/1",
        "https://ozon.ru/",
        "https://user:pass@ozon.ru/product/1",
    ],
)
def test_reject_invalid_or_unsupported_url(url) -> None:
    with pytest.raises(ValueError):
        parse_listing_url(url)
