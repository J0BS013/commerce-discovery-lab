from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event

import pytest

from commerce_lab.domain.models import Product
from commerce_lab.engine.autocomplete import Autocomplete
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.search import RankedResult, SearchEngine, SearchStrategy
from commerce_lab.engine.service import SearchIndex, SearchService


def _index(version: str, product_id: str) -> SearchIndex:
    engine = SearchEngine(
        [
            Product(
                product_id,
                "Café Mug",
                "",
                "Brand",
                "kitchen",
                (),
                100,
                True,
                datetime(2025, 1, 1, tzinfo=UTC),
            ),
        ]
    )
    autocomplete = Autocomplete(
        engine.document_frequencies(), [f"cafe {version}"], engine.normalize_query
    )
    return SearchIndex(version, engine, autocomplete)


def test_cache_uses_normalized_query_canonical_filters_and_limit() -> None:
    service = SearchService(_index("v1", "p1"))
    original = service.rank(
        "CAFÉ!", SearchFilters(categories=frozenset({"kitchen", "outdoors"}))
    )
    same = service.rank(
        "cafe", SearchFilters(categories=frozenset({"outdoors", "kitchen"}))
    )
    assert original.ranking is same.ranking
    assert (
        service.rank("cafe", SearchFilters(in_stock=False)).ranking.reason
        == "no_matches"
    )
    assert service.rank("cafe", limit=0).ranking.hits == ()
    assert service.rank("cafe").ranking.hits


def test_cache_clears_when_index_version_changes() -> None:
    first = _index("v1", "p1")
    service = SearchService(first, cache_capacity=2)
    old = service.rank("cafe")
    assert service.rank("cafe").ranking is old.ranking
    service.replace_index(_index("v2", "p2"))
    new = service.rank("cafe")
    assert new.index_version == "v2"
    assert new.ranking.hits[0].item_id == "p2"
    assert [item.term for item in service.suggest("cafe v")] == ["cafe v2"]
    service.replace_index(first)
    back = service.rank("cafe")
    assert back == old
    assert back.ranking is not old.ranking


def test_inflight_old_index_does_not_overwrite_new_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _index("v1", "p1")
    service = SearchService(first, cache_capacity=1)
    started, resume = Event(), Event()
    original_rank = first.engine.rank

    def paused_rank(
        query: str,
        filters: SearchFilters,
        *,
        limit: int,
        strategy: SearchStrategy,
        synthetic_user_id: str | None,
    ) -> RankedResult:
        started.set()
        assert resume.wait(timeout=5)
        return original_rank(
            query,
            filters,
            limit=limit,
            strategy=strategy,
            synthetic_user_id=synthetic_user_id,
        )

    monkeypatch.setattr(first.engine, "rank", paused_rank)
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(service.rank, "cafe")
        try:
            assert started.wait(timeout=5)
            service.replace_index(_index("v2", "p2"))
            new = service.rank("cafe")
        finally:
            resume.set()
        assert pending.result(timeout=5).index_version == "v1"
    assert service.rank("cafe").ranking is new.ranking
