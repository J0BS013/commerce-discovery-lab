"""Bounded heap selection with deterministic score and ID ordering."""

import heapq
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class ScoredItem:
    item_id: str
    score: float


@dataclass(frozen=True, slots=True)
class _HeapEntry:
    item: ScoredItem

    def __lt__(self, other: "_HeapEntry") -> bool:
        if self.item.score == other.item.score:
            return self.item.item_id > other.item.item_id
        return self.item.score < other.item.score


class TopKSelector:
    """Keep the worst retained candidate at the root of a heap of at most k items."""

    @staticmethod
    def select(scored_items: Iterable[ScoredItem], k: int) -> tuple[ScoredItem, ...]:
        """Return descending finite scores with item ID ascending on ties."""
        if k < 0:
            raise ValueError("Top-K limit cannot be negative")
        if k == 0:
            return ()
        heap: list[_HeapEntry] = []
        for item in scored_items:
            if not isfinite(item.score):
                raise ValueError("Top-K requires finite scores")
            entry = _HeapEntry(item)
            if len(heap) < k:
                heapq.heappush(heap, entry)
            elif heap[0] < entry:
                heapq.heapreplace(heap, entry)
        return tuple(entry.item for entry in sorted(heap, reverse=True))
