"""Assemble one verified snapshot and one demo event writer at startup."""

import os
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pyarrow.parquet as pq
from fastapi import HTTPException, Request

from commerce_lab.data.events import EventStore
from commerce_lab.data.manifest import resolve_snapshot_path, validate_snapshot
from commerce_lab.data.parquet import SCHEMAS
from commerce_lab.data.repository import (
    prepare_search_index,
    read_products,
    read_training_baskets,
)
from commerce_lab.engine.recommendations import RecommendationEngine
from commerce_lab.engine.search import SearchEngine
from commerce_lab.engine.service import SearchService


@dataclass(frozen=True, slots=True)
class Settings:
    profile: str = "tiny"
    seed: int = 42
    data_root: Path = Path("data")
    event_log: Path = Path("artifacts/demo/events.jsonl")
    max_products: int = 100_000
    max_snapshot_bytes: int = 256 * 1024 * 1024
    diagnostics: bool = False

    @classmethod
    def from_environment(cls) -> "Settings":
        return cls(
            profile=os.getenv("COMMERCE_PROFILE", "tiny"),
            seed=int(os.getenv("COMMERCE_SEED", "42")),
            data_root=Path(os.getenv("COMMERCE_DATA_ROOT", "data")),
            event_log=Path(
                os.getenv("COMMERCE_EVENT_LOG", "artifacts/demo/events.jsonl")
            ),
            max_products=int(os.getenv("COMMERCE_MAX_PRODUCTS", "100000")),
            max_snapshot_bytes=int(
                os.getenv("COMMERCE_MAX_SNAPSHOT_BYTES", "268435456")
            ),
            diagnostics=os.getenv("COMMERCE_DIAGNOSTICS") == "1",
        )


@dataclass(frozen=True, slots=True)
class Runtime:
    profile: str
    dataset_version: str
    index_version: str
    loaded_at: datetime
    categories: tuple[str, ...]
    catalog: SearchEngine
    search: SearchService
    recommendations: RecommendationEngine
    events: EventStore


@contextmanager
def load_runtime(settings: Settings) -> Iterator[Runtime]:
    directory = resolve_snapshot_path(
        settings.data_root, settings.profile, settings.seed
    )
    if (
        sum((directory / f"{name}.parquet").stat().st_size for name in SCHEMAS)
        > settings.max_snapshot_bytes
    ):
        raise ValueError("Snapshot exceeds the configured byte limit")
    with pq.ParquetFile(directory / "products.parquet") as products_file:
        if products_file.metadata.num_rows > settings.max_products:
            raise ValueError("Catalog exceeds the configured product limit")
    manifest = validate_snapshot(directory, settings.profile, settings.seed)
    version = str(manifest["dataset_version"])
    products = list(read_products(directory))
    purchase_counts: Counter[str] = Counter()

    def training_baskets() -> Iterator[tuple[str, ...]]:
        for basket in read_training_baskets(directory):
            purchase_counts.update(basket)
            yield basket

    recommendations = RecommendationEngine(products, training_baskets())
    index = prepare_search_index(directory, version, products, purchase_counts)
    with EventStore.open(settings.event_log) as events:
        yield Runtime(
            settings.profile,
            version,
            index.version,
            datetime.now(UTC),
            tuple(sorted({product.category for product in products})),
            index.engine,
            SearchService(index),
            recommendations,
            events,
        )


def runtime_or_none(request: Request) -> Runtime | None:
    return cast(Runtime | None, getattr(request.app.state, "runtime", None))


def require_runtime(request: Request) -> Runtime:
    runtime = runtime_or_none(request)
    if runtime is None:
        raise HTTPException(
            status_code=503,
            detail="Discovery index unavailable. Check the local API startup log.",
        )
    return runtime
