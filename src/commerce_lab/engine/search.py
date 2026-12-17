"""Pure Python lexical retrieval and ranking over a fixed product snapshot."""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import Literal

from commerce_lab.domain.models import Product
from commerce_lab.domain.tokenizer import DEFAULT_TOKENIZER, Tokenizer
from commerce_lab.engine.filters import FilterSet, SearchFilters
from commerce_lab.engine.ranking import DEFAULT_BM25, BM25Config, bm25_scores
from commerce_lab.structures.catalog import ProductCatalog
from commerce_lab.structures.inverted_index import InvertedIndex
from commerce_lab.structures.topk import ScoredItem, TopKSelector

_NO_FILTERS = SearchFilters()
LEXICAL_STRATEGY_ID = "lexical_v1"
EmptyReason = Literal["empty_query", "no_matches"]


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    product_ids: tuple[str, ...]
    reason: EmptyReason | None = None


@dataclass(frozen=True, slots=True)
class RankedResult:
    hits: tuple[ScoredItem, ...]
    total_candidates: int = 0
    reason: EmptyReason | None = None
    strategy_id: str = LEXICAL_STRATEGY_ID


class SearchEngine:
    """Scan or union postings using identical tokenization, filters, and ID ordering."""

    def __init__(
        self,
        products: Iterable[Product],
        tokenizer: Tokenizer = DEFAULT_TOKENIZER,
        *,
        bm25: BM25Config = DEFAULT_BM25,
    ) -> None:
        self._catalog = ProductCatalog(products)
        self._tokenizer = tokenizer
        self._filters = FilterSet(self._catalog)
        self._bm25 = bm25

    @cached_property
    def _index(self) -> InvertedIndex:
        index = InvertedIndex(self._tokenizer)
        index.build(self._catalog)
        return index

    @property
    def product_count(self) -> int:
        return len(self._catalog)

    @property
    def term_count(self) -> int:
        return self._index.term_count

    def document_frequencies(self) -> Iterable[tuple[str, int]]:
        return self._index.document_frequencies()

    def normalize_query(self, text: str) -> str:
        return self._tokenizer.normalize(text)

    def search(
        self,
        query: str,
        filters: SearchFilters = _NO_FILTERS,
        *,
        strategy: Literal["naive", "indexed"] = "indexed",
    ) -> RetrievalResult:
        """Retrieve IDs with any query token, then apply hard filters."""
        if strategy not in ("naive", "indexed"):
            raise ValueError(f"Unknown retrieval strategy: {strategy}")
        tokens = set(self._tokenizer.tokenize(query))
        if not tokens:
            return RetrievalResult((), "empty_query")
        if strategy == "naive":
            candidates = {
                product.product_id
                for product in self._catalog
                if not tokens.isdisjoint(
                    self._tokenizer.tokenize(product.search_text())
                )
            }
        else:
            candidates = self._index.candidates(tokens)
        ids = tuple(sorted(self._filters.apply(candidates, filters)))
        return RetrievalResult(ids, None if ids else "no_matches")

    def rank(
        self, query: str, filters: SearchFilters = _NO_FILTERS, *, limit: int = 10
    ) -> RankedResult:
        """Rank eligible OR matches by BM25, returning at most limit hits."""
        if not 0 <= limit <= 100:
            raise ValueError("Search limit must be between zero and 100")
        tokens = set(self._tokenizer.tokenize(query))
        if not tokens:
            return RankedResult((), reason="empty_query")
        index = self._index
        candidates = self._filters.apply(index.candidates(tokens), filters)
        if not candidates:
            return RankedResult((), reason="no_matches")
        hits = TopKSelector.select(
            bm25_scores(index, tokens, candidates, self._bm25), limit
        )
        return RankedResult(hits, len(candidates))
