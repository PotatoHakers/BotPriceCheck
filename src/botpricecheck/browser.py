import asyncio
import json
import os
import logging
import re
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from botpricecheck.adapters import (
    AdapterRegistry,
    MarketplaceAccessDenied,
    MarketplaceAdapterError,
)
from botpricecheck.domain import ListingSnapshot, Marketplace
from botpricecheck.marketplace_urls import parse_listing_url

logger = logging.getLogger(__name__)

CURRENCY_BY_MARKETPLACE = {
    Marketplace.OZON: "RUB",
    Marketplace.WILDBERRIES: "RUB",
    Marketplace.ONLINER: "BYN",
}
CHALLENGE_MARKERS = (
    "captcha",
    "verify you are human",
    "unusual traffic",
    "too many requests",
    "access denied",
    "доступ ограничен",
    "подозрительная активность",
    "проверка безопасности",
)


class BrowserChallengeError(MarketplaceAccessDenied):
    """The marketplace did not provide a normal product page."""


class PriceNotFoundError(MarketplaceAdapterError):
    """No reliable product price was present in the loaded page."""


@dataclass(frozen=True, slots=True)
class BrowserPage:
    url: str
    title: str
    html: str


class SeleniumBrowser:
    """A single regular Chrome session reused for all marketplace page loads.

    Browser commands are confined to one executor thread because WebDriver
    instances are not thread-safe. Requests are paced instead of being sent
    concurrently from multiple tabs or disguised browser profiles.
    """

    def __init__(
        self,
        *,
        headless: bool = True,
        page_load_timeout: int = 25,
        min_request_interval: float = 5.0,
        browser_binary: str | None = None,
    ) -> None:
        self.headless = headless
        self.page_load_timeout = page_load_timeout
        self.min_request_interval = min_request_interval
        self.browser_binary = browser_binary
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="pricecheck-chrome"
        )
        self._driver: webdriver.Chrome | None = None
        self._lock = asyncio.Lock()
        self._last_request_at = 0.0
        self._closed = False

    async def _run(self, function, *args):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, function, *args)

    def _start_sync(self) -> None:
        options = webdriver.ChromeOptions()
        if self.browser_binary:
            options.binary_location = self.browser_binary
        if self.headless:
            options.add_argument("--headless=new")
        options.add_argument("--window-size=1440,1000")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-dev-shm-usage")
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            options.add_argument("--no-sandbox")
        options.page_load_strategy = "eager"
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(self.page_load_timeout)
        self._driver = driver

    async def start(self) -> None:
        if self._closed:
            raise RuntimeError("Browser session has already been closed.")
        if self._driver is None:
            await self._run(self._start_sync)

    def _load_sync(self, url: str) -> BrowserPage:
        if self._driver is None:
            raise RuntimeError("Browser has not been started.")
        try:
            self._driver.get(url)
            WebDriverWait(self._driver, self.page_load_timeout).until(
                lambda driver: driver.execute_script("return document.readyState")
                in ("interactive", "complete")
            )
        except TimeoutException as exc:
            # Selenium may time out after the DOM became usable. Keep the page
            # only if the browser actually navigated to the requested URL.
            try:
                expected_marketplace = parse_listing_url(url).marketplace
                loaded_marketplace = parse_listing_url(self._driver.current_url).marketplace
            except ValueError:
                raise MarketplaceAdapterError(
                    "The browser did not remain on a supported product page after timeout."
                ) from exc
            if loaded_marketplace is not expected_marketplace:
                raise MarketplaceAdapterError(
                    "The browser was redirected to a different marketplace after timeout."
                ) from exc
            logger.warning("Page load timed out; inspecting the loaded document: %s", url)
        except WebDriverException as exc:
            raise MarketplaceAdapterError(f"Chrome could not load the product page: {exc}") from exc

        try:
            WebDriverWait(self._driver, min(12, self.page_load_timeout)).until(
                _driver_has_product_price
            )
        except TimeoutException:
            # Keep the final DOM for structured-data fallback and a clear parser
            # error. A random JSON-LD script alone is not proof the price loaded.
            logger.warning("No product-price element appeared before timeout: %s", url)

        return BrowserPage(
            url=self._driver.current_url,
            title=self._driver.title or "",
            html=self._driver.page_source or "",
        )

    async def fetch(self, url: str) -> BrowserPage:
        if self._closed:
            raise RuntimeError("Browser session has been closed.")
        async with self._lock:
            if self._driver is None:
                await self.start()
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < self.min_request_interval:
                await asyncio.sleep(self.min_request_interval - elapsed)
            try:
                page = await self._run(self._load_sync, url)
            finally:
                self._last_request_at = time.monotonic()

        if is_access_challenge(page.title, page.html):
            raise BrowserChallengeError(
                "The marketplace returned a security check or access restriction. "
                "The bot will not attempt to bypass it."
            )
        return page

    def _close_sync(self) -> None:
        if self._driver is not None:
            try:
                self._driver.quit()
            finally:
                self._driver = None

    async def close(self) -> None:
        if self._closed:
            return
        try:
            async with self._lock:
                if self._driver is not None:
                    await self._run(self._close_sync)
        finally:
            self._closed = True
            await asyncio.to_thread(self._executor.shutdown, True, cancel_futures=True)


def is_access_challenge(title: str, html: str) -> bool:
    visible_text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
    content = f"{title}\n{visible_text[:10_000]}".lower()
    return any(marker in content for marker in CHALLENGE_MARKERS)


def _decimal_from_text(raw_value: str) -> Decimal | None:
    value = (
        raw_value.replace("\u00a0", " ")
        .replace("\u202f", " ")
        .replace("\u2009", " ")
        .replace(" ", "")
        .strip()
    )
    value = re.sub(r"[^0-9,.-]", "", value)
    if not value or value in {".", ",", "-"}:
        return None

    if "," in value and "." in value:
        decimal_separator = "," if value.rfind(",") > value.rfind(".") else "."
        thousands_separator = "." if decimal_separator == "," else ","
        value = value.replace(thousands_separator, "")
        if decimal_separator == ",":
            value = value.replace(",", ".")
    elif "," in value:
        tail = value.rsplit(",", 1)[-1]
        value = value.replace(",", ".") if len(tail) in (1, 2) else value.replace(",", "")

    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None



DISPLAY_PRICE_RE = re.compile(
    r"(?<!\d)(\d[\d\s\u00a0\u202f\u2009]*(?:[.,]\d{1,2})?)"
    r"\s*(?:₽|руб(?:\.|лей|ля|ль)?|RUB|₸|KZT|тг|BYN|Br)"
    r"(?![A-Za-zА-Яа-я])",
    re.IGNORECASE,
)


def _display_price_from_text(raw_value: str) -> Decimal | None:
    """Read the first amount that is explicitly presented as a product price."""
    match = DISPLAY_PRICE_RE.search(raw_value)
    if match is None:
        return None
    return _decimal_from_text(match.group(1))


def _driver_has_product_price(driver) -> bool:
    """Wait for a real price value, not merely for an arbitrary JSON-LD script."""
    for selector in (
        '[data-widget="webPrice"]',
        '[data-widget="price"]',
        'meta[property="product:price:amount"]',
        'meta[property="og:price:amount"]',
        'meta[itemprop="price"]',
        '[itemprop="price"]',
    ):
        for element in driver.find_elements(By.CSS_SELECTOR, selector):
            if selector.startswith("[data-widget"):
                raw_value = (
                    element.get_attribute("innerText")
                    or element.text
                    or element.get_attribute("content")
                    or ""
                )
                value = _display_price_from_text(raw_value)
            else:
                raw_value = (
                    element.get_attribute("content")
                    or element.get_attribute("value")
                    or element.text
                    or ""
                )
                value = _decimal_from_text(raw_value)
            if value is not None and value > 0:
                return True
    return False


def _json_values(value: Any):
    if isinstance(value, dict):
        yield value
        for nested in value.values():
            yield from _json_values(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _json_values(nested)


def _structured_product(soup: BeautifulSoup) -> tuple[str | None, str | None, str | None]:
    for script in soup.select('script[type="application/ld+json"]'):
        raw = script.string or script.get_text()
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue
        for node in _json_values(data):
            node_type = node.get("@type", [])
            types = node_type if isinstance(node_type, list) else [node_type]
            if not any(item in {"Product", "ProductGroup"} for item in types):
                continue
            name = node.get("name") if isinstance(node.get("name"), str) else None
            offer = node.get("offers")
            offers = offer if isinstance(offer, list) else [offer]
            for item in offers:
                if not isinstance(item, dict):
                    continue
                price = item.get("price") or item.get("lowPrice")
                currency = item.get("priceCurrency")
                if price is not None:
                    return name, str(price), str(currency) if currency else None
            direct_price = node.get("price") or node.get("lowPrice")
            if direct_price is not None:
                currency = node.get("priceCurrency")
                return name, str(direct_price), str(currency) if currency else None
    return None, None, None



def _visible_ozon_price(soup: BeautifulSoup) -> Decimal | None:
    """Extract the primary displayed price from Ozon's product-price widget."""
    for selector in ('[data-widget="webPrice"]', '[data-widget="price"]'):
        for element in soup.select(selector):
            raw_value = (
                element.get("content")
                or element.get("value")
                or element.get_text(" ", strip=True)
            )
            price = _display_price_from_text(str(raw_value))
            if price is not None and price > 0:
                return price
    return None


def parse_product_page(
    html: str,
    *,
    marketplace: Marketplace,
    url: str,
    observed_at=None,
    default_currency: str | None = None,
) -> ListingSnapshot:
    """Extract a price from structured product metadata, not arbitrary page text."""
    soup = BeautifulSoup(html, "html.parser")
    name, structured_price, structured_currency = _structured_product(soup)

    # Prefer the main price shown to the customer. Ozon loads this widget
    # dynamically; JSON-LD and Open Graph are retained as fallbacks.
    visible_price = (
        _visible_ozon_price(soup) if marketplace is Marketplace.OZON else None
    )
    price_value = structured_price
    if price_value is None:
        for selector in (
            'meta[property="product:price:amount"]',
            'meta[property="og:price:amount"]',
            'meta[itemprop="price"]',
            'meta[name="price"]',
        ):
            element = soup.select_one(selector)
            if element and element.get("content"):
                price_value = element["content"]
                break

    if price_value is None:
        element = soup.select_one('[itemprop="price"]')
        if element:
            price_value = (
                element.get("content")
                or element.get("value")
                or element.get_text(" ", strip=True)
            )

    price = (
        visible_price
        if visible_price is not None
        else _decimal_from_text(str(price_value))
        if price_value is not None
        else None
    )
    if price is None or price <= 0:
        raise PriceNotFoundError(
            "No reliable price was found in Ozon's displayed price widget or product metadata."
        )

    page_name = (
        name
        or (soup.select_one('meta[property="og:title"]') or {}).get("content")
        or (soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else None)
        or urlparse(url).path.rstrip("/").split("/")[-1]
        or marketplace.value
    )
    currency = None
    for selector in (
        'meta[property="product:price:currency"]',
        'meta[property="og:price:currency"]',
    ):
        element = soup.select_one(selector)
        if element and element.get("content"):
            currency = element["content"].strip().upper()
            break
    currency = (
        (structured_currency or "").upper()
        or currency
        or default_currency
        or CURRENCY_BY_MARKETPLACE[marketplace]
    )

    return ListingSnapshot(
        marketplace=marketplace,
        url=url,
        title=page_name.strip()[:500],
        price=price,
        currency=currency,
        observed_at=observed_at or datetime.now(timezone.utc),
    )


class BrowserMarketplaceAdapter:
    def __init__(self, marketplace: Marketplace, browser: SeleniumBrowser) -> None:
        self._marketplace = marketplace
        self._browser = browser

    @property
    def marketplace(self) -> Marketplace:
        return self._marketplace

    def can_handle(self, url: str) -> bool:
        try:
            return parse_listing_url(url).marketplace is self._marketplace
        except ValueError:
            return False

    async def fetch_listing(self, url: str) -> ListingSnapshot:
        parsed = parse_listing_url(url)
        if parsed.marketplace is not self._marketplace:
            raise MarketplaceAdapterError("This URL belongs to a different marketplace.")

        page = await self._browser.fetch(url)
        try:
            loaded_marketplace = parse_listing_url(page.url).marketplace
        except ValueError as exc:
            raise MarketplaceAccessDenied(
                "The browser was redirected away from a product listing."
            ) from exc
        if loaded_marketplace is not parsed.marketplace:
            raise MarketplaceAccessDenied(
                "The browser was redirected to a different marketplace."
            )
        try:
            return parse_product_page(
                page.html,
                marketplace=self._marketplace,
                url=url,
                default_currency=parsed.currency,
            )
        except PriceNotFoundError as exc:
            raise MarketplaceAdapterError(
                f"{self._marketplace.value}: {exc}"
            ) from exc


def build_browser_registry(browser: SeleniumBrowser) -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register(BrowserMarketplaceAdapter(Marketplace.OZON, browser))
    return registry
