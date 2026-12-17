"""Product lookup by unique ID."""

from collections.abc import Iterable, Iterator

from commerce_lab.domain.models import Product


class ProductCatalog:
    """O(n) space, with expected O(1) and worst-case O(n) hash-map lookup."""

    def __init__(self, products: Iterable[Product] = ()) -> None:
        self._products: dict[str, Product] = {}
        for product in products:
            self.add(product)

    def add(self, product: Product) -> None:
        """Reject duplicate IDs without modifying the catalog."""
        if product.product_id in self._products:
            raise ValueError(f"Duplicate product ID: {product.product_id}")
        self._products[product.product_id] = product

    def get(self, product_id: str) -> Product | None:
        return self._products.get(product_id)

    def remove(self, product_id: str) -> Product | None:
        return self._products.pop(product_id, None)

    def __iter__(self) -> Iterator[Product]:
        return iter(self._products.values())

    def __len__(self) -> int:
        return len(self._products)
