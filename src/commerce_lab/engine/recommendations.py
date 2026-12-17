"""Item-to-item recommendations and a category popularity baseline."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import islice
from typing import Literal

from commerce_lab.domain.models import Product
from commerce_lab.structures.catalog import ProductCatalog
from commerce_lab.structures.graph import DEFAULT_BASKET_LIMIT, CooccurrenceGraph

RecommendationStrategy = Literal["cooccurrence_v1", "category_popularity_v1"]
_Rationale = Literal[
    "shared_training_baskets", "category_popularity", "category_popularity_fallback"
]


class UnknownProductError(LookupError):
    """The recommendation anchor does not exist in this snapshot."""


@dataclass(frozen=True, slots=True)
class RecommendationHit:
    product_id: str
    score: float
    rationale: _Rationale
    strategy_id: RecommendationStrategy


@dataclass(frozen=True, slots=True)
class RecommendationResult:
    product_id: str
    strategy_id: RecommendationStrategy
    hits: tuple[RecommendationHit, ...]


class RecommendationEngine:
    """Fit cooccurrence and popularity from the same immutable training input."""

    def __init__(
        self,
        products: Iterable[Product],
        train_baskets: Iterable[Iterable[str]],
        *,
        basket_limit: int = DEFAULT_BASKET_LIMIT,
    ) -> None:
        self._catalog = ProductCatalog(products)
        self._in_stock = frozenset(
            product.product_id for product in self._catalog if product.in_stock
        )
        self._graph = CooccurrenceGraph(basket_limit)
        self._graph.fit(
            (item_id for item_id in basket if self._catalog.get(item_id) is not None)
            for basket in train_baskets
        )
        categories: dict[str, list[str]] = defaultdict(list)
        for product in self._catalog:
            if product.in_stock:
                categories[product.category].append(product.product_id)
        for ids in categories.values():
            ids.sort(key=lambda item_id: (-self._graph.basket_count(item_id), item_id))
        self._categories = categories

    def recommend(
        self,
        product_id: str,
        *,
        strategy: RecommendationStrategy = "cooccurrence_v1",
        limit: int = 10,
        exclude_ids: frozenset[str] = frozenset(),
    ) -> RecommendationResult:
        """Return graph neighbors first, then same-category popularity when needed."""
        if not 1 <= limit <= 50:
            raise ValueError("Recommendation limit must be between one and 50")
        if strategy not in ("cooccurrence_v1", "category_popularity_v1"):
            raise ValueError(f"Unknown recommendation strategy: {strategy}")
        product = self._catalog.get(product_id)
        if product is None:
            raise UnknownProductError(product_id)

        neighbors: tuple[RecommendationHit, ...] = ()
        rationale: _Rationale = "category_popularity"
        if strategy == "cooccurrence_v1":
            neighbors = tuple(
                RecommendationHit(
                    hit.item_id, hit.score, "shared_training_baskets", strategy
                )
                for hit in self._graph.neighbors(
                    product_id,
                    limit,
                    eligible_ids=self._in_stock,
                    excluded_ids=exclude_ids,
                )
            )
            rationale = "category_popularity_fallback"
        excluded = exclude_ids.union(
            (product_id,), (hit.product_id for hit in neighbors)
        )
        category_ids = (
            item_id
            for item_id in self._categories.get(product.category, ())
            if item_id not in excluded
        )
        category_hits = tuple(
            RecommendationHit(
                item_id,
                self._graph.basket_count(item_id),
                rationale,
                "category_popularity_v1",
            )
            for item_id in islice(category_ids, limit - len(neighbors))
        )
        return RecommendationResult(product_id, strategy, neighbors + category_hits)
