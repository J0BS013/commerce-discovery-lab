import json
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from commerce_lab.data.generator import generate_snapshot
from commerce_lab.data.manifest import file_hash, validate_snapshot
from commerce_lab.data.profiles import (
    TEST_START,
    VALIDATION_START,
    WINDOW_END,
    WINDOW_START,
)
from commerce_lab.data.repository import read_products
from commerce_lab.domain.tokenizer import Tokenizer
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.search import SearchEngine


@pytest.fixture(scope="module")
def tiny(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_snapshot("tiny", 42, tmp_path_factory.mktemp("tiny"))


def test_snapshot_is_byte_reproducible(tiny: Path, tmp_path: Path) -> None:
    duplicate = generate_snapshot("tiny", 42, tmp_path / "duplicate")
    alternate = generate_snapshot("tiny", 43, tmp_path / "alternate")
    actual_hashes = {path.name: file_hash(path) for path in tiny.iterdir()}
    assert actual_hashes == {path.name: file_hash(path) for path in duplicate.iterdir()}
    assert actual_hashes["products.parquet"] != file_hash(
        alternate / "products.parquet"
    )
    assert duplicate == generate_snapshot("tiny", 42, tmp_path / "duplicate")


def test_rejects_manifest_mismatch(tmp_path: Path) -> None:
    directory = generate_snapshot("tiny", 42, tmp_path)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["products.parquet"]["sha256"] = "invalid"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="manifest does not match"):
        generate_snapshot("tiny", 42, tmp_path)


def test_snapshot_relations_and_temporal_order(tiny: Path) -> None:
    tables = {
        path.stem: pq.read_table(path).to_pylist() for path in tiny.glob("*.parquet")
    }
    products = {row["product_id"]: row for row in tables["products"]}
    users = {row["user_id"]: row for row in tables["users"]}
    sessions = {row["session_id"]: row for row in tables["sessions"]}
    queries = {row["query_id"]: row for row in tables["queries"]}
    events = tables["events"]
    assert len(products) == len(tables["products"]) == 100
    assert len(users) == len(tables["users"]) == 30
    assert len(events) == len({row["event_id"] for row in events}) == 1_000
    assert (
        len(sessions)
        == len(tables["sessions"])
        == len(queries)
        == len(tables["queries"])
    )
    assert {row["event_type"] for row in events} == {
        "search",
        "click",
        "add_to_cart",
        "purchase",
    }
    assert {row["source"] for row in events} == {"synthetic"}
    assert [row["timestamp"] for row in events] == sorted(
        row["timestamp"] for row in events
    )

    exposures: dict[str, list[str]] = {query_id: [] for query_id in queries}
    for impression in tables["impressions"]:
        query_id, product_id = impression["query_id"], impression["product_id"]
        assert product_id not in exposures[query_id]
        assert impression["rank"] == len(exposures[query_id]) + 1
        assert impression["score"] is None
        assert impression["shown_at"] >= queries[query_id]["requested_at"]
        assert products[product_id]["in_stock"]
        exposures[query_id].append(product_id)

    for session in sessions.values():
        start, end = session["started_at"], session["ended_at"]
        assert WINDOW_START <= start <= end < WINDOW_END
        assert start.utcoffset().total_seconds() == end.utcoffset().total_seconds() == 0
        assert not any(start < cut <= end for cut in (VALIDATION_START, TEST_START))
        assert session["user_id"] is None or session["user_id"] in users

    for query_id, query in queries.items():
        assert query["requested_at"] == sessions[query["session_id"]]["started_at"]
        assert query["result_count"] == len(exposures[query_id])
        assert query["normalized_query"] == Tokenizer().normalize(query["query_text"])
        assert query["latency_ms"] is None

    for event in events:
        query = queries[event["query_id"]]
        session = sessions[event["session_id"]]
        assert query["session_id"] == event["session_id"]
        assert session["user_id"] == event["user_id"]
        assert query["requested_at"] <= event["timestamp"] <= session["ended_at"]
        if event["event_type"] == "search":
            assert event["product_id"] is None
        else:
            assert event["product_id"] in exposures[event["query_id"]]
        if event["event_type"] == "purchase":
            assert event["order_id"]
            assert event["amount_cents"] == products[event["product_id"]]["price_cents"]
        else:
            assert event["order_id"] is event["amount_cents"] is None


def test_tiny_retrieval_equivalence(tiny: Path) -> None:
    validate_snapshot(tiny, "tiny", 42)
    engine = SearchEngine(read_products(tiny))
    filters = SearchFilters(in_stock=True)
    queries = pq.read_table(tiny / "queries.parquet").column("query_text").to_pylist()
    for query in set(queries):
        assert isinstance(query, str)
        assert engine.search(query, filters, strategy="naive") == engine.search(
            query, filters
        )
    assert engine.search("wireless headphones", filters).product_ids
    assert engine.search("space telescope", filters).reason == "no_matches"
