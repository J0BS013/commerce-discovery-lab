"""Hard product constraints shared by both retrieval paths."""

from collections.abc import Iterable
from dataclasses import dataclass

from commerce_lab.structures.catalog import ProductCatalog


@dataclass(frozen=True, slots=True)
class SearchFilters:
    categories: frozenset[str] = frozenset()
    min_price_cents: int | None = None
    max_price_cents: int | None = None
    in_stock: bool | None = None

    def __post_init__(self) -> None:
        minimum, maximum = self.min_price_cents, self.max_price_cents
        if (minimum is not None and minimum < 0) or (
            maximum is not None and maximum < 0
        ):
            raise ValueError("Price bounds cannot be negative")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("Minimum price cannot exceed maximum price")


class FilterSet:
    """Apply filters in expected O(m) time and space for m supplied candidate IDs."""

    def __init__(self, catalog: ProductCatalog) -> None:
        self._catalog = catalog

    def apply(
        self, candidate_ids: Iterable[str], selected_filters: SearchFilters
    ) -> set[str]:
        """Use OR within categories and AND across stock, category, and price."""
        filters = selected_filters
        results: set[str] = set()
        for product_id in set(candidate_ids):
            product = self._catalog.get(product_id)
            if product is None:
                continue
            if filters.categories and product.category not in filters.categories:
                continue
            if filters.in_stock is not None and product.in_stock != filters.in_stock:
                continue
            if (
                filters.min_price_cents is not None
                and product.price_cents < filters.min_price_cents
            ):
                continue
            if (
                filters.max_price_cents is not None
                and product.price_cents > filters.max_price_cents
            ):
                continue
            results.add(product_id)
        return results
