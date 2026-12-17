"""Generate immutable synthetic snapshots with deterministic Parquet output."""

import json
import random
from bisect import bisect_right
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.parquet as pq

from commerce_lab.data.manifest import (
    DEFAULT_DATA_ROOT,
    file_hash,
    manifest_for,
    snapshot_path,
    validate_snapshot,
)
from commerce_lab.data.parquet import SCHEMAS
from commerce_lab.data.profiles import (
    PROFILES,
    TEST_START,
    VALIDATION_START,
    WINDOW_END,
    WINDOW_START,
    Profile,
)
from commerce_lab.data.repository import read_products
from commerce_lab.domain.tokenizer import Tokenizer
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.search import SearchEngine

_PRODUCT_TYPES = (
    ("electronics", "Wireless Headphones", "Bluetooth travel audio"),
    ("electronics", "Wireless Keyboard", "Compact mechanical layout"),
    ("electronics", "USB-C Hub", "Multiport laptop adapter"),
    ("kitchen", "Manual Coffee Grinder", "Adjustable burr for home brewing"),
    ("kitchen", "Café Travel Mug", "Insulated steel drinkware"),
    ("outdoors", "Trail Backpack", "Lightweight day pack"),
    ("outdoors", "Wireless Camping Lantern", "Rechargeable tent lighting"),
)
_BRANDS = ("Avenlark", "Brimnook", "Orrivale", "Tessaforge")
_COLORS = ("Black", "Blue", "Silver", "Green")
_QUERY_TEXTS = (
    "wireless headphones",
    "wireless",
    "USB-C hub",
    "wireless keyboard",
    "coffee grinder",
    "cafe mug",
    "backpack",
    "camping lantern",
    "wireles hedfones",
    "trvel backpack",
    "space telescope",
)
_FUNNEL = ("search", "click", "add_to_cart", "purchase")
_BATCH_ROWS = 8_192
_HISTORICAL_CREATION = WINDOW_START - timedelta(days=1)


def _write_catalog(directory: Path, size: Profile, rng: random.Random) -> None:
    products = []
    for number in range(size.products):
        category, title, description = _PRODUCT_TYPES[number % len(_PRODUCT_TYPES)]
        brand = rng.choice(_BRANDS)
        color = rng.choice(_COLORS)
        model = f"X{number % 1000:03d}"
        products.append(
            {
                "product_id": f"p_{number:07d}",
                "title": f"{brand} {color} {title} {model}",
                "description": description,
                "brand": brand,
                "category": category,
                "attributes_json": json.dumps(
                    {"color": color, "model": model}, sort_keys=True
                ),
                "price_cents": rng.randrange(799, 25_000),
                "in_stock": rng.random() < 0.85,
                "created_at": _HISTORICAL_CREATION,
            }
        )
    users = [
        {
            "user_id": f"u_{number:07d}",
            "segment": rng.choice(("occasional", "regular", "enthusiast")),
            "created_at": _HISTORICAL_CREATION,
        }
        for number in range(size.users)
    ]
    for table, rows in (("products", products), ("users", users)):
        pq.write_table(
            pa.Table.from_pylist(rows, schema=SCHEMAS[table]),
            directory / f"{table}.parquet",
        )


def _write_activity(directory: Path, size: Profile, rng: random.Random) -> None:
    tokenizer = Tokenizer()
    products = list(read_products(directory))
    prices = {product.product_id: product.price_cents for product in products}
    engine = SearchEngine(products, tokenizer)
    pools = {
        query: engine.search(query, SearchFilters(in_stock=True)).product_ids
        for query in _QUERY_TEXTS
    }
    index_version = f"lexical-v1-{file_hash(directory / 'products.parquet')}"
    window = WINDOW_END - WINDOW_START
    step = window // size.events
    cuts = [
        -((WINDOW_START - boundary) // step)
        for boundary in (VALIDATION_START, TEST_START)
    ]
    cuts.append(size.events)
    tables = ("sessions", "queries", "impressions", "events")
    with ExitStack() as stack:
        writers = {
            table: stack.enter_context(
                pq.ParquetWriter(directory / f"{table}.parquet", SCHEMAS[table])
            )
            for table in tables
        }
        buffers: dict[str, list[dict[str, object]]] = {table: [] for table in tables}

        def flush(table: str) -> None:
            if buffers[table]:
                writers[table].write_table(
                    pa.Table.from_pylist(buffers[table], schema=SCHEMAS[table])
                )
                buffers[table].clear()

        event_number = session_number = 0
        while event_number < size.events:
            session_id = f"s_{session_number:07d}"
            query_id = f"q_{session_number:07d}"
            user_id: str | None = f"u_{rng.randrange(size.users):07d}"
            if rng.random() < 0.05:
                user_id = None
            query = rng.choice(_QUERY_TEXTS)
            candidates = pools[query]
            shown = rng.sample(candidates, min(5, len(candidates)))
            remaining_in_split = cuts[bisect_right(cuts, event_number)] - event_number
            depth = min(
                rng.choices((1, 2, 3, 4), weights=(50, 30, 12, 8))[0] if shown else 1,
                remaining_in_split,
            )
            primary = min(shown) if shown else None
            items = [primary]
            if depth == len(_FUNNEL) and len(shown) > 1 and remaining_in_split >= 7:
                if rng.random() < 0.5:
                    items.append(
                        rng.choice([item for item in shown if item != primary])
                    )
            activity = [("search", None)] + [
                (event_type, item_id)
                for event_type in _FUNNEL[1:depth]
                for item_id in items
            ]
            started_at = WINDOW_START + event_number * step
            buffers["sessions"].append(
                {
                    "session_id": session_id,
                    "user_id": user_id,
                    "started_at": started_at,
                    "ended_at": started_at + (len(activity) - 1) * step,
                }
            )
            buffers["queries"].append(
                {
                    "query_id": query_id,
                    "session_id": session_id,
                    "query_text": query,
                    "normalized_query": tokenizer.normalize(query),
                    "requested_at": started_at,
                    "strategy": "synthetic_lexical_exposure",
                    "filters_json": '{"in_stock":true}',
                    "index_version": index_version,
                    "latency_ms": None,
                    "result_count": len(shown),
                }
            )
            for rank, product_id in enumerate(shown, start=1):
                buffers["impressions"].append(
                    {
                        "query_id": query_id,
                        "product_id": product_id,
                        "rank": rank,
                        "score": None,
                        "shown_at": started_at,
                    }
                )
            for offset, (event_type, item_id) in enumerate(activity):
                purchase = event_type == "purchase"
                buffers["events"].append(
                    {
                        "event_id": f"e_{event_number:07d}",
                        "timestamp": started_at + offset * step,
                        "event_type": event_type,
                        "session_id": session_id,
                        "user_id": user_id,
                        "query_id": query_id,
                        "product_id": item_id,
                        "source": "synthetic",
                        "order_id": f"o_{session_number:07d}" if purchase else None,
                        "amount_cents": prices[item_id]
                        if purchase and item_id is not None
                        else None,
                    }
                )
                event_number += 1
            session_number += 1
            for table in tables:
                if len(buffers[table]) >= _BATCH_ROWS:
                    flush(table)
        for table in tables:
            flush(table)


def generate_snapshot(profile: str, seed: int, root: Path = DEFAULT_DATA_ROOT) -> Path:
    """Publish a complete snapshot via a same-filesystem rename, or verify a prior run."""
    target = snapshot_path(root, profile, seed)
    if target.exists():
        validate_snapshot(target, profile, seed)
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".generating-") as temporary:
        stage = Path(temporary) / "snapshot"
        stage.mkdir()
        size = PROFILES[profile]
        rng = random.Random(seed)
        _write_catalog(stage, size, rng)
        _write_activity(stage, size, rng)
        metadata = manifest_for(stage, profile, seed)
        (stage / "manifest.json").write_bytes(
            (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode("utf-8")
        )
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            validate_snapshot(target, profile, seed)
    return target
