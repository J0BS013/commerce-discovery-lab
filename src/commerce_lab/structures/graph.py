"""Sparse undirected item cooccurrence weighted by shared training baskets."""

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable
from itertools import combinations

from commerce_lab.structures.topk import ScoredItem, TopKSelector

DEFAULT_BASKET_LIMIT = 50


class CooccurrenceGraph:
    """Count each distinct item and unordered pair at most once per basket."""

    def __init__(self, basket_limit: int = DEFAULT_BASKET_LIMIT) -> None:
        if basket_limit < 2:
            raise ValueError("Basket limit must be at least two")
        self._basket_limit = basket_limit
        self._adjacency: dict[str, Counter[str]] = {}
        self._basket_counts: Counter[str] = Counter()

    def fit(self, train_baskets: Iterable[Iterable[str]]) -> None:
        """Replace counts using the first distinct items up to the basket limit."""
        adjacency: dict[str, Counter[str]] = defaultdict(Counter)
        basket_counts: Counter[str] = Counter()
        for basket in train_baskets:
            items: set[str] = set()
            for item_id in basket:
                items.add(item_id)
                if len(items) == self._basket_limit:
                    break
            basket_counts.update(items)
            for left, right in combinations(items, 2):
                adjacency[left][right] += 1
                adjacency[right][left] += 1
        self._adjacency = adjacency
        self._basket_counts = basket_counts

    def basket_count(self, item_id: str) -> int:
        """Return the number of training baskets containing the item after capping."""
        return self._basket_counts[item_id]

    def neighbors(
        self,
        item_id: str,
        k: int,
        *,
        eligible_ids: Collection[str] | None = None,
        excluded_ids: Collection[str] = (),
    ) -> tuple[ScoredItem, ...]:
        """Select eligible neighbors by shared-basket count, breaking ties by ID."""
        scores = (
            ScoredItem(neighbor, count)
            for neighbor, count in self._adjacency.get(item_id, {}).items()
            if neighbor not in excluded_ids
            and (eligible_ids is None or neighbor in eligible_ids)
        )
        return TopKSelector.select(scores, k)
