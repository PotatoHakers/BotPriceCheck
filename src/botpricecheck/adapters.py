from typing import Protocol

from botpricecheck.domain import ListingSnapshot, Marketplace


class MarketplaceAdapterError(Exception):
    """Base class for marketplace connector errors."""


class MarketplaceAccessDenied(MarketplaceAdapterError):
    """The configured source does not permit this request."""


class MarketplaceRateLimited(MarketplaceAdapterError):
    """The source asked the client to reduce its request rate."""


class MarketplaceAdapter(Protocol):
    @property
    def marketplace(self) -> Marketplace: ...

    def can_handle(self, url: str) -> bool:
        """Return whether this adapter recognizes the listing URL."""
        ...

    async def fetch_listing(self, url: str) -> ListingSnapshot:
        """Fetch a listing using an API, partner feed or other permitted source."""
        ...


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[Marketplace, MarketplaceAdapter] = {}

    def register(self, adapter: MarketplaceAdapter) -> None:
        if adapter.marketplace in self._adapters:
            raise ValueError(f"Adapter already registered: {adapter.marketplace}")
        self._adapters[adapter.marketplace] = adapter

    @property
    def has_adapters(self) -> bool:
        return bool(self._adapters)

    def get(self, marketplace: Marketplace) -> MarketplaceAdapter:
        try:
            return self._adapters[marketplace]
        except KeyError as exc:
            raise LookupError(f"No configured adapter for {marketplace}") from exc

    def for_url(self, url: str) -> MarketplaceAdapter:
        matches = [adapter for adapter in self._adapters.values() if adapter.can_handle(url)]
        if len(matches) != 1:
            raise LookupError(f"Expected exactly one adapter for URL, found {len(matches)}")
        return matches[0]
