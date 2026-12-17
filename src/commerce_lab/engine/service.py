"""Versioned ranked search and autocomplete with a bounded result cache."""

from dataclasses import dataclass
from threading import Lock

from commerce_lab.engine.autocomplete import Autocomplete, Suggestion
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.search import (
    LEXICAL_STRATEGY_ID,
    RankedResult,
    SearchEngine,
    SearchStrategy,
)
from commerce_lab.structures.lru import LRUCache

_NO_FILTERS = SearchFilters()
_CacheKey = tuple[str, str, SearchFilters, int, str, str | None]


@dataclass(frozen=True, slots=True)
class SearchIndex:
    version: str
    engine: SearchEngine
    autocomplete: Autocomplete
    dataset_version: str | None = None


@dataclass(frozen=True, slots=True)
class VersionedRanking:
    index_version: str
    ranking: RankedResult


class SearchService:
    """Serve immutable snapshots and serialize cache and index replacement operations."""

    def __init__(self, index: SearchIndex, cache_capacity: int = 128) -> None:
        self._index = index
        self._cache: LRUCache[_CacheKey, RankedResult] = LRUCache(cache_capacity)
        self._lock = Lock()

    def replace_index(self, index: SearchIndex) -> None:
        """Activate a prepared snapshot and clear cached results atomically."""
        with self._lock:
            self._index = index
            self._cache.invalidate()

    def rank(
        self,
        query: str,
        filters: SearchFilters = _NO_FILTERS,
        *,
        limit: int = 10,
        strategy: SearchStrategy = LEXICAL_STRATEGY_ID,
        synthetic_user_id: str | None = None,
    ) -> VersionedRanking:
        with self._lock:
            index = self._index
        normalized = index.engine.normalize_query(query)
        identity = synthetic_user_id if strategy == "personalized_v1" else None
        key = (index.version, normalized, filters, limit, strategy, identity)
        with self._lock:
            if self._index is index:
                cached = self._cache.get(key)
                if cached is not None:
                    return VersionedRanking(index.version, cached)
        result = index.engine.rank(
            query, filters, limit=limit, strategy=strategy, synthetic_user_id=identity
        )
        with self._lock:
            if self._index is index:
                self._cache.put(key, result)
        return VersionedRanking(index.version, result)

    def suggest(self, prefix: str, limit: int = 10) -> tuple[Suggestion, ...]:
        with self._lock:
            index = self._index
        return index.autocomplete.suggest(prefix, limit)
