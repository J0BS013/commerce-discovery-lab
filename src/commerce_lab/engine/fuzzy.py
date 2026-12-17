"""Opt-in bounded edit-distance rewrites for unknown alphabetic terms."""

from collections import defaultdict
from collections.abc import Iterable

MAX_EDITS = 2
MAX_TOKEN_LENGTH = 32
MAX_REWRITES = 4
MAX_TERMS_PER_LENGTH = 1024


def edit_distance(left: str, right: str, limit: int = MAX_EDITS) -> int:
    """Return Levenshtein distance or limit + 1 using a diagonal band."""
    if limit < 0:
        raise ValueError("Edit distance limit must be nonnegative")
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    missing = limit + 1
    previous = dict(enumerate(range(min(len(right), limit) + 1)))
    for i, character in enumerate(left, 1):
        current = {0: i} if i <= limit else {}
        for j in range(max(1, i - limit), min(len(right), i + limit) + 1):
            current[j] = min(
                previous.get(j, missing) + 1,
                current.get(j - 1, missing) + 1,
                previous.get(j - 1, missing) + (character != right[j - 1]),
            )
        if min(current.values(), default=missing) > limit:
            return missing
        previous = current
    return min(previous.get(len(right), missing), missing)


class FuzzyVocabulary:
    """Pick the closest in-vocabulary term, then break ties by DF and lexical order."""

    def __init__(self, frequencies: Iterable[tuple[str, int]]) -> None:
        terms: dict[int, list[tuple[str, int]]] = defaultdict(list)
        for term, frequency in frequencies:
            if term.isalpha() and 3 <= len(term) <= MAX_TOKEN_LENGTH:
                terms[len(term)].append((term, frequency))
        self._terms = {
            length: sorted(bucket, key=lambda item: (-item[1], item[0]))[
                :MAX_TERMS_PER_LENGTH
            ]
            for length, bucket in terms.items()
        }

    def rewrite(self, token: str) -> str | None:
        if not token.isalpha() or not 5 <= len(token) <= MAX_TOKEN_LENGTH:
            return None
        options = (
            (edit_distance(token, term), -frequency, term)
            for length in range(len(token) - MAX_EDITS, len(token) + MAX_EDITS + 1)
            for term, frequency in self._terms.get(length, ())
        )
        best = min((item for item in options if item[0] <= MAX_EDITS), default=None)
        return best[2] if best else None
