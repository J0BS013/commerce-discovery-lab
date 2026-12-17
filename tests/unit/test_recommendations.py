from datetime import UTC, datetime

import pytest

from commerce_lab.domain.models import Product
from commerce_lab.engine.recommendations import (
    RecommendationEngine,
    RecommendationHit,
    UnknownProductError,
)
from commerce_lab.structures.graph import CooccurrenceGraph
from commerce_lab.structures.topk import ScoredItem


def _product(
    product_id: str, category: str = "kitchen", *, in_stock: bool = True
) -> Product:
    return Product(
        product_id,
        "Sample Product",
        "",
        "Brand",
        category,
        (),
        100,
        in_stock,
        datetime(2025, 1, 1, tzinfo=UTC),
    )


def test_graph_counts_each_pair_once_per_basket_and_is_symmetric() -> None:
    graph = CooccurrenceGraph()
    graph.fit([["a", "b", "a", "b"], ["b", "a", "c"], ["c", "c"], []])
    assert graph.neighbors("a", 10) == (ScoredItem("b", 2), ScoredItem("c", 1))
    assert graph.neighbors("b", 10) == (ScoredItem("a", 2), ScoredItem("c", 1))
    assert graph.neighbors("c", 10) == (ScoredItem("a", 1), ScoredItem("b", 1))
    assert graph.basket_count("a") == 2
    assert graph.basket_count("c") == 2
    assert graph.neighbors("a", 1, eligible_ids={"c"}) == (ScoredItem("c", 1),)
    assert graph.neighbors("unknown", 10) == graph.neighbors("a", 0) == ()


def test_graph_basket_cap_counts_first_distinct_ids_and_refit_replaces_state() -> None:
    graph = CooccurrenceGraph(basket_limit=2)
    graph.fit([iter(("z", "z", "b", "a"))])
    assert graph.neighbors("z", 10) == (ScoredItem("b", 1),)
    assert graph.basket_count("a") == 0
    graph.fit([["a"]])
    assert graph.neighbors("z", 10) == ()
    assert graph.basket_count("z") == 0
    assert graph.basket_count("a") == 1
    assert graph.neighbors("a", 10) == ()
    with pytest.raises(ValueError, match="Basket limit"):
        CooccurrenceGraph(basket_limit=1)


@pytest.fixture
def recommender() -> RecommendationEngine:
    return RecommendationEngine(
        [
            _product("anchor"),
            _product("b"),
            _product("c"),
            _product("d"),
            _product("unavailable", in_stock=False),
            _product("neighbor", "electronics"),
            _product("only", "outdoors"),
        ],
        [
            ["anchor", "unavailable", "anchor"],
            ["anchor", "unavailable"],
            ["anchor", "neighbor", "b"],
            ["c"],
            ["c", "c"],
            ["foreign", "b"],
        ],
    )


def test_recommender_filters_before_top_k_and_fills_without_duplicates(
    recommender: RecommendationEngine,
) -> None:
    results = recommender.recommend("anchor", limit=4)
    assert results.strategy_id == "cooccurrence_v1"
    assert results.hits == (
        RecommendationHit("b", 1, "shared_training_baskets", "cooccurrence_v1"),
        RecommendationHit("neighbor", 1, "shared_training_baskets", "cooccurrence_v1"),
        RecommendationHit(
            "c", 2, "category_popularity_fallback", "category_popularity_v1"
        ),
        RecommendationHit(
            "d", 0, "category_popularity_fallback", "category_popularity_v1"
        ),
    )
    assert recommender.recommend("anchor", limit=1).hits == results.hits[:1]


def test_baseline_and_cold_start_order_by_category_popularity(
    recommender: RecommendationEngine,
) -> None:
    baseline = recommender.recommend("anchor", strategy="category_popularity_v1")
    assert baseline.strategy_id == "category_popularity_v1"
    assert [(hit.product_id, hit.score) for hit in baseline.hits] == [
        ("b", 2),
        ("c", 2),
        ("d", 0),
    ]
    assert all(hit.rationale == "category_popularity" for hit in baseline.hits)
    cold_start = recommender.recommend("d", limit=3)
    assert [hit.product_id for hit in cold_start.hits] == ["anchor", "b", "c"]
    assert all(
        hit.rationale == "category_popularity_fallback" for hit in cold_start.hits
    )
    assert recommender.recommend("only").hits == ()


def test_empty_history_and_unknown_anchor() -> None:
    engine = RecommendationEngine([_product("a"), _product("b")], [])
    assert engine.recommend("a").hits == (
        RecommendationHit(
            "b", 0, "category_popularity_fallback", "category_popularity_v1"
        ),
    )
    with pytest.raises(UnknownProductError, match="missing"):
        engine.recommend("missing")
    with pytest.raises(ValueError, match="limit"):
        engine.recommend("a", limit=51)
