import pytest

from botpricecheck.adapters import AdapterRegistry
from botpricecheck.domain import ListingSnapshot, Marketplace


class FakeAdapter:
    marketplace = Marketplace.ONLINER

    def can_handle(self, url: str) -> bool:
        return "onliner.by" in url

    async def fetch_listing(self, url: str) -> ListingSnapshot:
        raise NotImplementedError


def test_registry_resolves_url() -> None:
    registry = AdapterRegistry()
    adapter = FakeAdapter()
    registry.register(adapter)
    assert registry.for_url("https://catalog.onliner.by/example") is adapter


def test_registry_rejects_duplicate_marketplace() -> None:
    registry = AdapterRegistry()
    registry.register(FakeAdapter())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(FakeAdapter())


def test_registry_requires_exactly_one_match() -> None:
    registry = AdapterRegistry()
    with pytest.raises(LookupError, match="found 0"):
        registry.for_url("https://example.com/item")
