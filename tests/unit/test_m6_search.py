from datetime import UTC, datetime
from itertools import product

import pytest

from commerce_lab.domain.models import Product
from commerce_lab.engine.autocomplete import Autocomplete
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.fuzzy import edit_distance
from commerce_lab.engine.search import SearchEngine
from commerce_lab.engine.service import SearchIndex, SearchService


def _product(
    product_id: str, title: str, category: str, *, in_stock: bool = True
) -> Product:
    return Product(
        product_id,
        title,
        "",
        "Brand",
        category,
        (),
        100,
        in_stock,
        datetime(2025, 1, 1, tzinfo=UTC),
    )


def _reference_distance(left: str, right: str) -> int:
    row = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        next_row = [i]
        for j, b in enumerate(right, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (a != b)))
        row = next_row
    return row[-1]


def test_banded_edit_distance_matches_full_matrix_reference() -> None:
    words = [
        "".join(chars) for size in range(5) for chars in product("ab", repeat=size)
    ]
    for left, right in product(words, repeat=2):
        for limit in range(3):
            assert edit_distance(left, right, limit) == min(
                _reference_distance(left, right), limit + 1
            )


def test_fuzzy_rewrites_unknown_words_and_preserves_model_ids_and_hard_filters() -> (
    None
):
    engine = SearchEngine(
        [
            _product("a", "Wireless Headphones X019", "electronics"),
            _product("b", "Wireless Headphones X020", "electronics", in_stock=False),
        ]
    )
    assert engine.rank("wireles").hits == ()
    fuzzy = engine.rank("wireles", SearchFilters(in_stock=True), strategy="fuzzy_v1")
    assert fuzzy.corrections == (("wireles", "wireless"),)
    assert [hit.item_id for hit in fuzzy.hits] == ["a"]
    assert engine.rank("X021", strategy="fuzzy_v1").hits == ()
    assert engine.rank("X019", strategy="fuzzy_v1").corrections == ()


def test_personalized_affinity_and_cache_identity() -> None:
    engine = SearchEngine(
        [
            _product("a", "Wireless Headphones", "electronics"),
            _product("b", "Wireless Lantern", "outdoors"),
        ],
        category_affinities={"u_1": {"electronics": 1.0}, "u_2": {"outdoors": 1.0}},
    )
    autocomplete = Autocomplete(
        engine.document_frequencies(), [], engine.normalize_query
    )
    service = SearchService(SearchIndex("version", engine, autocomplete))
    first = service.rank(
        "wireless", strategy="personalized_v1", synthetic_user_id="u_1"
    )
    second = service.rank(
        "wireless", strategy="personalized_v1", synthetic_user_id="u_2"
    )
    cold = service.rank("wireless", strategy="personalized_v1")
    assert [hit.item_id for hit in first.ranking.hits] == ["a", "b"]
    assert [hit.item_id for hit in second.ranking.hits] == ["b", "a"]
    assert second.ranking.hits[0].score == pytest.approx(0.15)
    assert all(hit.affinity == hit.score == 0 for hit in cold.ranking.hits)
    assert (
        service.rank(
            "wireless", strategy="personalized_v1", synthetic_user_id="u_1"
        ).ranking
        is first.ranking
    )
