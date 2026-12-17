import math
import random
from datetime import UTC, datetime

import pytest

from commerce_lab.domain.models import Product
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.ranking import DEFAULT_BM25, BM25Config
from commerce_lab.engine.search import SearchEngine
from commerce_lab.structures.topk import ScoredItem, TopKSelector


def _product(product_id: str, text: str, in_stock: bool = True) -> Product:
    return Product(
        product_id,
        text,
        "",
        "Brand",
        "electronics",
        (),
        100,
        in_stock,
        datetime(2025, 1, 1, tzinfo=UTC),
    )


def test_bm25_matches_hand_calculation_and_deduplicates_terms() -> None:
    engine = SearchEngine(
        [
            _product("a", "headphones headphones travel"),
            _product("b", "headphones"),
            _product("c", "travel bag"),
        ]
    )
    result = engine.rank("headphones HEADPHONES missing")
    idf = math.log(1 + 1.5 / 2.5)
    expected_a = idf * 2 * 2.2 / (2 + 1.2 * (0.25 + 0.75 * 3 / 2))
    expected_b = idf * 2.2 / (1 + 1.2 * (0.25 + 0.75 / 2))
    assert result == engine.rank("headphones missing")
    assert result.strategy_id == "lexical_v1"
    assert result.total_candidates == 2
    assert [item.item_id for item in result.hits] == ["b", "a"]
    assert [item.score for item in result.hits] == pytest.approx(
        [expected_b, expected_a]
    )


def test_bm25_filters_before_top_k_and_keeps_corpus_statistics() -> None:
    engine = SearchEngine(
        [_product("a", "wireless wireless", False), _product("b", "wireless case")]
    )
    unfiltered = engine.rank("wireless")
    filtered = engine.rank("wireless", SearchFilters(in_stock=True), limit=1)
    assert filtered.total_candidates == 1
    assert filtered.hits == unfiltered.hits[1:]
    assert filtered.hits[0].item_id == "b"


def test_bm25_empty_conditions_and_config() -> None:
    assert SearchEngine([]).rank("wireless").reason == "no_matches"
    assert SearchEngine([_product("a", "!")]).rank("wireless").hits == ()
    product = _product("a", "wireless wireless")
    engine = SearchEngine([product])
    assert engine.rank(" !").reason == "empty_query"
    assert engine.rank("missing").reason == "no_matches"
    zero = engine.rank("wireless", limit=0)
    assert zero.total_candidates == 1 and zero.hits == ()
    assert DEFAULT_BM25 == BM25Config(1.2, 0.75)
    configured = SearchEngine([product], bm25=BM25Config(k1=0))
    assert configured.rank("wireless").hits[0].score == pytest.approx(math.log(4 / 3))
    assert (
        engine.rank("wireless").hits[0].score
        > configured.rank("wireless").hits[0].score
    )


@pytest.mark.parametrize(
    ("k1", "b"), [(-1, 0.75), (math.inf, 0.75), (1.2, 1.01), (1.2, math.nan)]
)
def test_invalid_bm25_config(k1: float, b: float) -> None:
    with pytest.raises(ValueError, match="BM25"):
        BM25Config(k1, b)


def test_bm25_tie_breaks_by_id() -> None:
    engine = SearchEngine(
        [_product(product_id, "wireless") for product_id in ("z", "a", "ab")]
    )
    ranked = engine.rank("wireless", limit=2)
    assert [item.item_id for item in ranked.hits] == ["a", "ab"]
    assert all(math.isfinite(item.score) for item in ranked.hits)


def test_hybrid_uses_frozen_popularity_and_zeros_constant_components() -> None:
    engine = SearchEngine(
        [
            _product("a", "wireless"),
            _product("b", "wireless"),
            _product("unmatched", "mug"),
        ],
        purchase_counts={"b": 3, "unmatched": 15},
    )
    popularity = engine.rank("wireless", strategy="popularity_v1")
    assert [(hit.item_id, hit.score) for hit in popularity.hits] == [
        ("b", 0.5),
        ("a", 0.0),
    ]
    hybrid = engine.rank("wireless", strategy="hybrid_v1")
    assert hybrid.zeroed_components == ("lexical_norm",)
    assert [(hit.item_id, hit.score) for hit in hybrid.hits] == [("b", 0.1), ("a", 0.0)]
    only = engine.rank("mug", strategy="hybrid_v1")
    assert only.zeroed_components == ("lexical_norm", "popularity_norm")
    assert only.hits[0].score == 0


def test_heap_matches_full_sort_on_seeded_lists() -> None:
    rng = random.Random(42)
    for size in range(50):
        inputs = [ScoredItem(str(index), rng.randrange(-5, 6)) for index in range(size)]
        rng.shuffle(inputs)
        ordered = sorted(inputs, key=lambda item: (-item.score, item.item_id))
        for limit in (0, 1, 5, size, size + 10):
            assert TopKSelector.select(iter(inputs), limit) == tuple(ordered[:limit])


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_heap_rejects_nonfinite_scores(value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        TopKSelector.select([ScoredItem("invalid", value)], 1)
