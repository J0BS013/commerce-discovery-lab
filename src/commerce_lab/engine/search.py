"""Pure Python, unranked lexical retrieval over a fixed product snapshot."""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import Literal

from commerce_lab.domain.models import Product
from commerce_lab.domain.tokenizer import DEFAULT_TOKENIZER, Tokenizer
from commerce_lab.engine.filters import FilterSet, SearchFilters
from commerce_lab.structures.catalog import ProductCatalog
from commerce_lab.structures.inverted_index import InvertedIndex

_NO_FILTERS = SearchFilters()


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    product_ids: tuple[str, ...]
    reason: Literal["empty_query", "no_matches"] | None = None


class SearchEngine:
    """Scan or union postings using identical tokenization, filters, and ID ordering."""

    def __init__(
        self, products: Iterable[Product], tokenizer: Tokenizer = DEFAULT_TOKENIZER
    ) -> None:
        self._catalog = ProductCatalog(products)
        self._tokenizer = tokenizer
        self._filters = FilterSet(self._catalog)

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
