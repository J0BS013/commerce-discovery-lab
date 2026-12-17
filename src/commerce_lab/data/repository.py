"""Parquet-backed product snapshot reader for the pure Python engine."""

import json
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from commerce_lab.domain.models import Product


def read_products(directory: Path) -> Iterator[Product]:
    """Read product records in file order, one Parquet batch at a time."""
    with pq.ParquetFile(directory / "products.parquet") as parquet:
        for batch in parquet.iter_batches():
            for row in batch.to_pylist():
                attributes = json.loads(row["attributes_json"])
                yield Product(
                    product_id=row["product_id"],
                    title=row["title"],
                    description=row["description"],
                    brand=row["brand"],
                    category=row["category"],
                    attributes=tuple(sorted(attributes.items())),
                    price_cents=row["price_cents"],
                    in_stock=row["in_stock"],
                    created_at=row["created_at"],
                )
