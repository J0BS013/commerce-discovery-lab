"""Parquet-backed product snapshot reader for the pure Python engine."""

import json
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from commerce_lab.data.manifest import validate_snapshot
from commerce_lab.data.profiles import VALIDATION_START
from commerce_lab.domain.models import Product
from commerce_lab.engine.autocomplete import Autocomplete
from commerce_lab.engine.search import SearchEngine
from commerce_lab.engine.service import SearchIndex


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


def read_training_queries(directory: Path) -> Iterator[str]:
    """Yield only queries strictly before the snapshot's validation boundary."""
    with pq.ParquetFile(directory / "queries.parquet") as parquet:
        for batch in parquet.iter_batches(columns=["query_text", "requested_at"]):
            for row in batch.to_pylist():
                if row["requested_at"] < VALIDATION_START:
                    yield row["query_text"]


def load_search_index(directory: Path, profile: str, seed: int) -> SearchIndex:
    """Verify the snapshot, then prepare both lexical and autocomplete indexes."""
    manifest = validate_snapshot(directory, profile, seed)
    engine = SearchEngine(read_products(directory))
    autocomplete = Autocomplete(
        engine.document_frequencies(),
        read_training_queries(directory),
        engine.normalize_query,
    )
    return SearchIndex(f"search-v2-{manifest['dataset_version']}", engine, autocomplete)
