from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from botpricecheck.domain import Marketplace


@dataclass(frozen=True, slots=True)
class ParsedListingUrl:
    marketplace: Marketplace
    canonical_url: str
    currency: str
    title_hint: str


_HOSTS: tuple[tuple[str, Marketplace, str], ...] = (
    ("ozon.ru", Marketplace.OZON, "RUB"),
    ("wildberries.ru", Marketplace.WILDBERRIES, "RUB"),
    ("wb.ru", Marketplace.WILDBERRIES, "RUB"),
    ("onliner.by", Marketplace.ONLINER, "BYN"),
)


def parse_listing_url(raw_url: str) -> ParsedListingUrl:
    """Validate a supported marketplace URL without making a network request."""
    candidate = raw_url.strip()
    if not candidate:
        raise ValueError("Ссылка пустая.")

    parsed = urlparse(candidate)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("Нужна полная HTTPS-ссылка на товар.")

    host = parsed.hostname.lower().rstrip(".")
    match = next(
        (
            (marketplace, currency)
            for domain, marketplace, currency in _HOSTS
            if host == domain or host.endswith(f".{domain}")
        ),
        None,
    )
    if match is None:
        raise ValueError("Пока поддерживаются только Ozon, Wildberries и каталог Onliner.")

    if parsed.username or parsed.password or parsed.port:
        raise ValueError("Ссылка содержит недопустимые параметры адреса.")
    if not parsed.path or parsed.path == "/":
        raise ValueError("Добавь ссылку именно на карточку товара, а не на главную страницу.")

    marketplace, currency = match
    canonical_url = parsed._replace(fragment="").geturl()
    segments = [part for part in parsed.path.split("/") if part]
    title_hint = unquote(segments[-1]).replace("-", " ").replace("_", " ")
    if title_hint.lower().endswith(".html"):
        title_hint = title_hint[:-5]
    title_hint = title_hint.strip()[:500] or host

    return ParsedListingUrl(
        marketplace=marketplace,
        canonical_url=canonical_url,
        currency=currency,
        title_hint=title_hint,
    )
