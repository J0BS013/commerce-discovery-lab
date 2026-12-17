"""Pure Python lexical retrieval and ranking over a fixed product snapshot."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cached_property
from math import log1p
from typing import Final, Literal

from commerce_lab.domain.models import Product
from commerce_lab.domain.tokenizer import DEFAULT_TOKENIZER, Tokenizer
from commerce_lab.engine.filters import FilterSet, SearchFilters
from commerce_lab.engine.fuzzy import MAX_REWRITES, MAX_TOKEN_LENGTH, FuzzyVocabulary
from commerce_lab.engine.ranking import DEFAULT_BM25, BM25Config, bm25_scores
from commerce_lab.structures.catalog import ProductCatalog
from commerce_lab.structures.inverted_index import InvertedIndex
from commerce_lab.structures.topk import ScoredItem, TopKSelector

_NO_FILTERS = SearchFilters()
StandardSearchStrategy = Literal["lexical_v1", "popularity_v1", "hybrid_v1"]
SearchStrategy = StandardSearchStrategy | Literal["fuzzy_v1", "personalized_v1"]
LEXICAL_STRATEGY_ID: Final = "lexical_v1"
SEARCH_STRATEGIES: tuple[StandardSearchStrategy, ...] = (
    "lexical_v1",
    "popularity_v1",
    "hybrid_v1",
)
EXPERIMENTAL_SEARCH_STRATEGIES: tuple[SearchStrategy, ...] = (
    "fuzzy_v1",
    "personalized_v1",
)
EmptyReason = Literal["empty_query", "no_matches"]


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    product_ids: tuple[str, ...]
    reason: EmptyReason | None = None


@dataclass(frozen=True, slots=True)
class RankedHit:
    item_id: str
    score: float
    lexical: float | None = None
    popularity: float | None = None
    affinity: float | None = None


@dataclass(frozen=True, slots=True)
class RankedResult:
    hits: tuple[RankedHit, ...]
    total_candidates: int = 0
    reason: EmptyReason | None = None
    strategy_id: SearchStrategy = LEXICAL_STRATEGY_ID
    zeroed_components: tuple[str, ...] = ()
    corrections: tuple[tuple[str, str], ...] = ()


class SearchEngine:
    """Scan or union postings using identical tokenization, filters, and ID ordering."""

    def __init__(
        self,
        products: Iterable[Product],
        tokenizer: Tokenizer = DEFAULT_TOKENIZER,
        *,
        bm25: BM25Config = DEFAULT_BM25,
        purchase_counts: Mapping[str, int] | None = None,
        category_affinities: Mapping[str, Mapping[str, float]] | None = None,
    ) -> None:
        self._catalog = ProductCatalog(products)
        self._tokenizer = tokenizer
        self._filters = FilterSet(self._catalog)
        self._bm25 = bm25
        self._purchase_counts = dict(purchase_counts or {})
        if any(value < 0 for value in self._purchase_counts.values()):
            raise ValueError("Purchase counts cannot be negative")
        self._popularity_scale = log1p(max(self._purchase_counts.values(), default=0))
        self._category_affinities = {
            user: dict(affinity)
            for user, affinity in (category_affinities or {}).items()
        }
        if any(
            not 0 <= value <= 1
            for user in self._category_affinities.values()
            for value in user.values()
        ):
            raise ValueError("Category affinity must be in [0, 1]")

    def get_product(self, product_id: str) -> Product | None:
        return self._catalog.get(product_id)

    def has_category_history(self, synthetic_user_id: str | None) -> bool:
        return bool(self._category_affinities.get(synthetic_user_id or ""))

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

    @cached_property
    def _fuzzy_vocabulary(self) -> FuzzyVocabulary:
        return FuzzyVocabulary(self.document_frequencies())

    def _corrections(self, tokens: set[str]) -> tuple[tuple[str, str], ...]:
        unknown = [
            token
            for token in sorted(tokens)
            if not self._index.postings(token)
            and token.isalpha()
            and 5 <= len(token) <= MAX_TOKEN_LENGTH
        ]
        return tuple(
            (token, replacement)
            for token in unknown[:MAX_REWRITES]
            if (replacement := self._fuzzy_vocabulary.rewrite(token)) is not None
        )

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
        self,
        query: str,
        filters: SearchFilters = _NO_FILTERS,
        *,
        limit: int = 10,
        strategy: SearchStrategy = LEXICAL_STRATEGY_ID,
        synthetic_user_id: str | None = None,
    ) -> RankedResult:
        """Rank eligible OR matches with lexical or frozen purchase features."""
        if not 0 <= limit <= 100:
            raise ValueError("Search limit must be between zero and 100")
        if strategy not in (*SEARCH_STRATEGIES, *EXPERIMENTAL_SEARCH_STRATEGIES):
            raise ValueError(f"Unknown search strategy: {strategy}")
        tokens = set(self._tokenizer.tokenize(query))
        if not tokens:
            return RankedResult((), reason="empty_query", strategy_id=strategy)
        index = self._index
        corrections = self._corrections(tokens) if strategy == "fuzzy_v1" else ()
        for token, replacement in corrections:
            tokens.discard(token)
            tokens.add(replacement)
        candidates = self._filters.apply(index.candidates(tokens), filters)
        if not candidates:
            return RankedResult(
                (), reason="no_matches", strategy_id=strategy, corrections=corrections
            )
        if strategy in (LEXICAL_STRATEGY_ID, "fuzzy_v1"):
            hits = TopKSelector.select(
                bm25_scores(index, tokens, candidates, self._bm25), limit
            )
            return RankedResult(
                tuple(
                    RankedHit(hit.item_id, hit.score, lexical=hit.score) for hit in hits
                ),
                len(candidates),
                strategy_id=strategy,
                corrections=corrections,
            )
        popularity = {
            item_id: log1p(self._purchase_counts.get(item_id, 0))
            / self._popularity_scale
            if self._popularity_scale
            else 0.0
            for item_id in candidates
        }
        if strategy == "popularity_v1":
            hits = TopKSelector.select(
                (ScoredItem(item_id, score) for item_id, score in popularity.items()),
                limit,
            )
            return RankedResult(
                tuple(
                    RankedHit(hit.item_id, hit.score, popularity=hit.score)
                    for hit in hits
                ),
                len(candidates),
                strategy_id=strategy,
            )
        lexical = {
            hit.item_id: hit.score
            for hit in bm25_scores(index, tokens, candidates, self._bm25)
        }
        low, high = min(lexical.values()), max(lexical.values())
        lexical_tied = low == high
        popularity_tied = min(popularity.values()) == max(popularity.values())
        zeroed = tuple(
            name
            for name, tied in (
                ("lexical_norm", lexical_tied),
                ("popularity_norm", popularity_tied),
            )
            if tied
        )
        lexical = {
            item_id: 0.0 if lexical_tied else (score - low) / (high - low)
            for item_id, score in lexical.items()
        }
        if popularity_tied:
            popularity = dict.fromkeys(candidates, 0.0)
        affinity: dict[str, float] = {}
        if strategy == "personalized_v1":
            history = self._category_affinities.get(synthetic_user_id or "", {})
            affinity = {
                product.product_id: history.get(product.category, 0.0)
                for item_id in candidates
                if (product := self._catalog.get(item_id)) is not None
            }
        lexical_weight = 0.65 if strategy == "personalized_v1" else 0.8
        hits = TopKSelector.select(
            (
                ScoredItem(
                    item_id,
                    lexical_weight * lexical[item_id]
                    + 0.2 * popularity[item_id]
                    + 0.15 * affinity.get(item_id, 0.0),
                )
                for item_id in candidates
            ),
            limit,
        )
        return RankedResult(
            tuple(
                RankedHit(
                    hit.item_id,
                    hit.score,
                    lexical[hit.item_id],
                    popularity[hit.item_id],
                    affinity.get(hit.item_id),
                )
                for hit in hits
            ),
            len(candidates),
            strategy_id=strategy,
            zeroed_components=zeroed,
        )
