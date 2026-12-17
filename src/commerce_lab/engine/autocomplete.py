"""Autocomplete term index built from the catalog and training query history."""

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from commerce_lab.structures.trie import Trie


@dataclass(frozen=True, slots=True)
class Suggestion:
    term: str
    score: float


def term_frequencies(
    document_frequencies: Iterable[tuple[str, int]],
    training_queries: Iterable[str],
    normalize: Callable[[str], str],
) -> Counter[str]:
    frequencies: Counter[str] = Counter()
    for term, count in document_frequencies:
        frequencies[term] += count
    frequencies.update(filter(None, map(normalize, training_queries)))
    return frequencies


class Autocomplete:
    """Add catalog document frequency and normalized training query frequency."""

    def __init__(
        self,
        document_frequencies: Iterable[tuple[str, int]],
        training_queries: Iterable[str],
        normalize: Callable[[str], str],
    ) -> None:
        self._normalize = normalize
        frequencies = term_frequencies(
            document_frequencies, training_queries, normalize
        )
        self._trie = Trie()
        for term, count in frequencies.items():
            self._trie.insert(term, count)

    def suggest(self, prefix: str, limit: int = 10) -> tuple[Suggestion, ...]:
        """Return up to ten suggestions by default, with a hard limit of twenty."""
        if not 1 <= limit <= 20:
            raise ValueError("Autocomplete limit must be between one and 20")
        entries = self._trie.suggest(self._normalize(prefix), limit)
        return tuple(Suggestion(entry.item_id, entry.score) for entry in entries)
