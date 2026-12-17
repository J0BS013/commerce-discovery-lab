"""Parquet-backed product snapshot reader for the pure Python engine."""

import json
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path

import pyarrow.parquet as pq

from commerce_lab.data.manifest import validate_snapshot
from commerce_lab.data.profiles import VALIDATION_START, WINDOW_START
from commerce_lab.domain.models import Product
from commerce_lab.engine.autocomplete import Autocomplete
from commerce_lab.engine.recommendations import RecommendationEngine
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
    counts: Counter[str] = Counter()
    for basket in read_training_baskets(directory):
        counts.update(basket)
    return prepare_search_index(
        directory, str(manifest["dataset_version"]), read_products(directory), counts
    )


def prepare_search_index(
    directory: Path,
    dataset_version: str,
    products: Iterable[Product],
    purchase_counts: Mapping[str, int],
) -> SearchIndex:
    engine = SearchEngine(products, purchase_counts=purchase_counts)
    autocomplete = Autocomplete(
        engine.document_frequencies(),
        read_training_queries(directory),
        engine.normalize_query,
    )
    return SearchIndex(f"search-v4-{dataset_version}", engine, autocomplete)


def read_training_baskets(directory: Path) -> Iterator[tuple[str, ...]]:
    """Deduplicate synthetic purchase lines by order and exclude incomplete training orders."""
    baskets: dict[str, dict[str, None] | None] = {}
    columns = ["timestamp", "event_type", "product_id", "source", "order_id"]
    with pq.ParquetFile(directory / "events.parquet") as parquet:
        for batch in parquet.iter_batches(columns=columns):
            for row in batch.to_pylist():
                if row["event_type"] != "purchase" or row["source"] != "synthetic":
                    continue
                order_id, product_id = row["order_id"], row["product_id"]
                if not order_id or not product_id:
                    raise ValueError(
                        "Synthetic purchase requires an order ID and product ID"
                    )
                if not WINDOW_START <= row["timestamp"] < VALIDATION_START:
                    baskets[order_id] = None
                    continue
                basket = baskets.setdefault(order_id, {})
                if basket is not None:
                    basket[product_id] = None
    yield from (tuple(basket) for basket in baskets.values() if basket)


def load_recommendation_engine(
    directory: Path, profile: str, seed: int
) -> RecommendationEngine:
    """Fit the recommender from verified products and pre-validation purchase baskets."""
    validate_snapshot(directory, profile, seed)
    return RecommendationEngine(
        read_products(directory), read_training_baskets(directory)
    )
