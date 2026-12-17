"""Parquet-backed product snapshot reader for the pure Python engine."""

import json
from collections import Counter, defaultdict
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


def load_search_index(
    directory: Path, profile: str, seed: int, *, include_affinity: bool = False
) -> SearchIndex:
    """Verify the snapshot, then prepare both lexical and autocomplete indexes."""
    manifest = validate_snapshot(directory, profile, seed)
    counts: Counter[str] = Counter()
    products = list(read_products(directory))
    categories = {product.product_id: product.category for product in products}
    history: dict[str, Counter[str]] = defaultdict(Counter)
    for user_id, basket in read_training_orders(directory):
        counts.update(basket)
        if include_affinity and user_id is not None:
            history[user_id].update(
                categories[item] for item in basket if item in categories
            )
    affinity = {
        user_id: {category: count / total for category, count in per_category.items()}
        for user_id, per_category in history.items()
        if (total := per_category.total())
    }
    return prepare_search_index(
        directory,
        str(manifest["dataset_version"]),
        products,
        counts,
        category_affinities=affinity if include_affinity else None,
    )


def prepare_search_index(
    directory: Path,
    dataset_version: str,
    products: Iterable[Product],
    purchase_counts: Mapping[str, int],
    *,
    category_affinities: Mapping[str, Mapping[str, float]] | None = None,
) -> SearchIndex:
    engine = SearchEngine(
        products,
        purchase_counts=purchase_counts,
        category_affinities=category_affinities,
    )
    autocomplete = Autocomplete(
        engine.document_frequencies(),
        read_training_queries(directory),
        engine.normalize_query,
    )
    prefix = "search-affinity-v6" if category_affinities is not None else "search-v4"
    return SearchIndex(
        f"{prefix}-{dataset_version}", engine, autocomplete, dataset_version
    )


def read_training_baskets(directory: Path) -> Iterator[tuple[str, ...]]:
    yield from (basket for _, basket in read_training_orders(directory))


def read_training_orders(
    directory: Path,
) -> Iterator[tuple[str | None, tuple[str, ...]]]:
    """Deduplicate synthetic purchase lines by order and exclude incomplete training orders."""
    baskets: dict[str, tuple[str | None, dict[str, None]] | None] = {}
    columns = ["timestamp", "event_type", "product_id", "source", "order_id", "user_id"]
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
                user_id = row["user_id"]
                order = baskets.setdefault(order_id, (user_id, {}))
                if order is not None:
                    owner, basket = order
                    if owner != user_id:
                        raise ValueError("Synthetic order contains multiple user IDs")
                    basket[product_id] = None
    for order in baskets.values():
        if order is not None:
            yield order[0], tuple(order[1])


def load_recommendation_engine(
    directory: Path, profile: str, seed: int
) -> RecommendationEngine:
    """Fit the recommender from verified products and pre-validation purchase baskets."""
    validate_snapshot(directory, profile, seed)
    return RecommendationEngine(
        read_products(directory), read_training_baskets(directory)
    )
