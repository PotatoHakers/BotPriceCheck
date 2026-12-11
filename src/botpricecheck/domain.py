from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum


class Marketplace(StrEnum):
    OZON = "ozon"
    WILDBERRIES = "wildberries"
    ONLINER = "onliner"


@dataclass(frozen=True, slots=True)
class ListingSnapshot:
    marketplace: Marketplace
    url: str
    title: str
    price: Decimal
    currency: str
    external_id: str | None = None
    seller_name: str | None = None
    is_available: bool = True
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        if not self.url.startswith(("https://", "http://")):
            raise ValueError("url must be an absolute HTTP(S) URL")
        if not self.title.strip():
            raise ValueError("title must not be empty")
        if not self.price.is_finite() or self.price < Decimal("0"):
            raise ValueError("price must be a finite, non-negative amount")
        if len(self.currency) != 3 or not self.currency.isalpha():
            raise ValueError("currency must be a three-letter code")
        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at must be timezone-aware")
