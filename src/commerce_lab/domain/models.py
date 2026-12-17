"""Immutable product records shared by the engine and snapshot repository."""

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class Product:
    product_id: str
    title: str
    description: str
    brand: str
    category: str
    attributes: tuple[tuple[str, str], ...]
    price_cents: int
    in_stock: bool
    created_at: datetime

    def __post_init__(self) -> None:
        if not all(
            value.strip() for value in (self.product_id, self.title, self.category)
        ):
            raise ValueError("Product ID, title, and category must be nonempty")
        if self.price_cents < 0:
            raise ValueError("Product price cannot be negative")
        if self.created_at.utcoffset() != timedelta(0):
            raise ValueError("Product creation timestamp must be UTC")
        if len(dict(self.attributes)) != len(self.attributes):
            raise ValueError("Product attribute names must be unique")

    def search_text(self) -> str:
        """Return title, description, and attribute names and values in key order."""
        attributes = (f"{name} {value}" for name, value in sorted(self.attributes))
        return " ".join((self.title, self.description, *attributes))
