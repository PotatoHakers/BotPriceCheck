import pytest

from botpricecheck.domain import Marketplace
from botpricecheck.marketplace_urls import parse_listing_url


@pytest.mark.parametrize(
    ("url", "currency"),
    [
        ("https://www.ozon.ru/product/example-123/", "RUB"),
        ("https://ozon.kz/product/example-123/", "KZT"),
        ("https://shop.ozon.by/t/short-link", "BYN"),
        ("ozon.ru/t/shared-link", "RUB"),
        ("http://www.ozon.ru/product/example-123/", "RUB"),
    ],
)
def test_parse_ozon_links_and_detect_currency(url, currency) -> None:
    parsed = parse_listing_url(url)
    assert parsed.marketplace is Marketplace.OZON
    assert parsed.currency == currency
    assert parsed.canonical_url.startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "ftp://www.ozon.ru/product/example",
        "https://www.wildberries.ru/catalog/123/detail.aspx",
        "https://catalog.onliner.by/smartphone/example",
        "https://example.com/product/1",
        "https://ozon.ru.attacker.com/product/1",
        "https://ozon.ru/",
        "https://user:pass@ozon.ru/product/1",
    ],
)
def test_reject_invalid_or_non_ozon_url(url) -> None:
    with pytest.raises(ValueError):
        parse_listing_url(url)
