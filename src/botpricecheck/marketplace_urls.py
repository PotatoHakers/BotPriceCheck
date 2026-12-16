from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from botpricecheck.domain import Marketplace


@dataclass(frozen=True, slots=True)
class ParsedListingUrl:
    marketplace: Marketplace
    canonical_url: str
    currency: str
    title_hint: str


_OZON_HOSTS: tuple[tuple[str, str], ...] = (
    ("ozon.ru", "RUB"),
    ("ozon.kz", "KZT"),
    ("ozon.by", "BYN"),
)


def parse_listing_url(raw_url: str) -> ParsedListingUrl:
    """Accept Ozon product URLs and normalize common shared-link formats."""
    candidate = raw_url.strip().strip("<>\\"'()[]{}.,;")
    if not candidate:
        raise ValueError("Ссылка пустая.")

    # Ozon links copied from the app are sometimes sent without a scheme.
    if "://" not in candidate:
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Нужна ссылка на товар Ozon.")

    host = parsed.hostname.lower().rstrip(".")
    currency = next(
        (
            currency
            for domain, currency in _OZON_HOSTS
            if host == domain or host.endswith(f".{domain}")
        ),
        None,
    )
    if currency is None:
        raise ValueError(
            "Сейчас принимаю только ссылки Ozon: ozon.ru, ozon.kz или ozon.by."
        )

    if parsed.username or parsed.password or parsed.port:
        raise ValueError("Ссылка содержит недопустимые параметры адреса.")
    if not parsed.path or parsed.path == "/":
        raise ValueError("Добавь ссылку именно на карточку товара, а не на главную страницу.")

    # Normalize HTTP and scheme-less copies to HTTPS before saving.
    canonical_url = parsed._replace(scheme="https", fragment="").geturl()
    segments = [part for part in parsed.path.split("/") if part]
    title_hint = unquote(segments[-1]).replace("-", " ").replace("_", " ")
    if title_hint.lower().endswith(".html"):
        title_hint = title_hint[:-5]
    title_hint = title_hint.strip()[:500] or host

    return ParsedListingUrl(
        marketplace=Marketplace.OZON,
        canonical_url=canonical_url,
        currency=currency,
        title_hint=title_hint,
    )
