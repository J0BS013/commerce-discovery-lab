from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from commerce_lab.data.parquet import SCHEMAS
from commerce_lab.data.profiles import TEST_START, VALIDATION_START, WINDOW_START
from commerce_lab.data.repository import read_training_baskets
from commerce_lab.domain.models import Product
from commerce_lab.engine.recommendations import RecommendationEngine


def test_training_baskets_exclude_boundary_future_crossing_and_nonpurchase_rows(
    tmp_path: Path,
) -> None:
    before = VALIDATION_START - timedelta(microseconds=1)
    events = [
        ("valid", "a", before, "purchase", "synthetic"),
        ("valid", "b", before, "purchase", "synthetic"),
        ("valid", "b", before, "purchase", "synthetic"),
        ("second", "b", WINDOW_START, "purchase", "synthetic"),
        ("crossing", "a", before, "purchase", "synthetic"),
        ("crossing", "c", VALIDATION_START, "purchase", "synthetic"),
        ("late", "a", TEST_START, "purchase", "synthetic"),
        ("late", "c", TEST_START, "purchase", "synthetic"),
        ("held_out_first", "c", TEST_START, "purchase", "synthetic"),
        ("held_out_first", "a", before, "purchase", "synthetic"),
        ("old", "c", WINDOW_START - timedelta(seconds=1), "purchase", "synthetic"),
        ("click", "c", before, "click", "synthetic"),
        ("demo", "c", before, "purchase", "demo"),
    ]
    rows = [
        {
            "order_id": order_id,
            "product_id": item,
            "timestamp": timestamp,
            "event_type": kind,
            "source": source,
        }
        for order_id, item, timestamp, kind, source in events
    ]
    pq.write_table(
        pa.Table.from_pylist(rows, schema=SCHEMAS["events"]),
        tmp_path / "events.parquet",
        row_group_size=2,
    )
    assert list(read_training_baskets(tmp_path)) == [("a", "b"), ("b",)]

    engine = RecommendationEngine(
        [
            Product(
                item,
                item,
                "",
                "Brand",
                "kitchen",
                (),
                100,
                True,
                datetime(2024, 1, 1, tzinfo=UTC),
            )
            for item in ("a", "b", "c")
        ],
        read_training_baskets(tmp_path),
    )
    shared, fallback = engine.recommend("a").hits
    assert (shared.product_id, shared.score, shared.rationale) == (
        "b",
        1,
        "shared_training_baskets",
    )
    assert (fallback.product_id, fallback.score) == ("c", 0)
    baseline = engine.recommend("a", strategy="category_popularity_v1")
    assert [(hit.product_id, hit.score) for hit in baseline.hits] == [
        ("b", 2),
        ("c", 0),
    ]
