from decimal import Decimal

import pytest

from botpricecheck.browser import (
    PriceNotFoundError,
    _decimal_from_text,
    parse_product_page,
)
from botpricecheck.domain import Marketplace


def test_decimal_parser_handles_common_price_formats() -> None:
    assert _decimal_from_text("39 990,00 ₽") == Decimal("39990.00")
    assert _decimal_from_text("1.299,90") == Decimal("1299.90")
    assert _decimal_from_text("1299.90") == Decimal("1299.90")
    assert _decimal_from_text("1,299.90") == Decimal("1299.90")


def test_parse_product_page_uses_open_graph_metadata() -> None:
    html = """
    <html><head>
      <meta property="og:title" content="Example phone">
      <meta property="product:price:amount" content="1299.90">
      <meta property="product:price:currency" content="RUB">
    </head><body><h1>Phone</h1></body></html>
    """
    snapshot = parse_product_page(
        html,
        marketplace=Marketplace.OZON,
        url="https://www.ozon.ru/product/example-123/",
    )
    assert snapshot.price == Decimal("1299.90")
    assert snapshot.currency == "RUB"
    assert snapshot.title == "Example phone"


def test_parse_product_page_reads_json_ld_offers() -> None:
    html = """
    <html><head>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "Example headphones",
        "offers": {
          "@type": "Offer",
          "price": "89.90",
          "priceCurrency": "BYN"
        }
      }
      </script>
    </head><body></body></html>
    """
    snapshot = parse_product_page(
        html,
        marketplace=Marketplace.OZON,
        url="https://www.ozon.by/product/example-headphones/",
    )
    assert snapshot.price == Decimal("89.90")
    assert snapshot.currency == "BYN"
    assert snapshot.title == "Example headphones"


def test_parser_does_not_treat_unrelated_offer_price_as_product_price() -> None:
    html = """
    <html><head>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "Offer",
        "name": "Shipping service",
        "price": "4.99",
        "priceCurrency": "BYN"
      }
      </script>
    </head><body><h1>Product without price</h1></body></html>
    """
    with pytest.raises(PriceNotFoundError):
        parse_product_page(
            html,
            marketplace=Marketplace.ONLINER,
            url="https://catalog.onliner.by/headphones/example",
        )


def test_parse_product_page_rejects_missing_price() -> None:
    with pytest.raises(PriceNotFoundError):
        parse_product_page(
            "<html><body><h1>Product without price</h1></body></html>",
            marketplace=Marketplace.OZON,
            url="https://www.ozon.ru/product/example-123/",
        )



def test_parse_ozon_reads_visible_web_price_widget() -> None:
    html = """
    <html><head><title>Example phone</title></head>
    <body>
      <h1>Example phone</h1>
      <div data-widget="webPrice">
        <span>12 990 ₽</span><del>14 990 ₽</del>
      </div>
    </body></html>
    """
    snapshot = parse_product_page(
        html,
        marketplace=Marketplace.OZON,
        url="https://www.ozon.ru/product/example-phone-123/",
    )
    assert snapshot.price == Decimal("12990")
    assert snapshot.title == "Example phone"


def test_ozon_visible_price_widget_takes_priority_over_metadata() -> None:
    html = """
    <html><head>
      <meta property="product:price:amount" content="15990">
      <meta property="product:price:currency" content="RUB">
    </head><body>
      <h1>Example phone</h1>
      <div data-widget="webPrice">13 490 ₽</div>
    </body></html>
    """
    snapshot = parse_product_page(
        html,
        marketplace=Marketplace.OZON,
        url="https://www.ozon.ru/product/example-phone-123/",
    )
    assert snapshot.price == Decimal("13490")


def test_parser_does_not_use_unrelated_prices_from_page_text() -> None:
    html = """
    <html><body>
      <h1>Example phone</h1>
      <p>Доставка: 500 ₽</p>
      <p>Похожие товары: 9 990 ₽</p>
    </body></html>
    """
    with pytest.raises(PriceNotFoundError):
        parse_product_page(
            html,
            marketplace=Marketplace.OZON,
            url="https://www.ozon.ru/product/example-phone-123/",
        )

def test_challenge_detection_ignores_hidden_script_references() -> None:
    from botpricecheck.browser import is_access_challenge

    html = """
    <html>
      <head><script>const captchaLibrary = "captcha";</script></head>
      <body><h1>Example product</h1><p>Price: 100</p></body>
    </html>
    """
    assert not is_access_challenge("Example", html)


def test_challenge_detection_recognizes_visible_security_page() -> None:
    from botpricecheck.browser import is_access_challenge

    html = "<html><body><h1>Подтвердите, что вы не робот</h1><p>CAPTCHA</p></body></html>"
    assert is_access_challenge("Security check", html)
