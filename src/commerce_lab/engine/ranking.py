"""BM25 scoring over prefiltered lexical candidates."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite, log1p

from commerce_lab.structures.inverted_index import InvertedIndex
from commerce_lab.structures.topk import ScoredItem


@dataclass(frozen=True, slots=True)
class BM25Config:
    k1: float = 1.2
    b: float = 0.75

    def __post_init__(self) -> None:
        if not isfinite(self.k1) or self.k1 < 0:
            raise ValueError("BM25 k1 must be finite and nonnegative")
        if not 0 <= self.b <= 1:
            raise ValueError("BM25 b must be between zero and one")


DEFAULT_BM25 = BM25Config()


def bm25_scores(
    index: InvertedIndex,
    tokens: Iterable[str],
    eligible_ids: set[str],
    config: BM25Config = DEFAULT_BM25,
) -> Iterable[ScoredItem]:
    """Accumulate scores in token order with corpus-wide document statistics."""
    average_length = index.average_length
    if not average_length or not eligible_ids:
        return

    scores: dict[str, float] = defaultdict(float)
    frequency_fraction = 1 / (config.k1 + 1)
    normalization_fraction = config.k1 / (config.k1 + 1)
    for token in sorted(set(tokens)):
        postings = index.postings(token)
        df = len(postings)
        idf = log1p((index.document_count - df + 0.5) / (df + 0.5))
        for product_id, tf in postings.items():
            if product_id in eligible_ids:
                norm = (
                    1
                    - config.b
                    + config.b * index.document_length(product_id) / average_length
                )
                # Divide both sides of the BM25 term-frequency ratio by k1 + 1.
                weight = tf / (tf * frequency_fraction + normalization_fraction * norm)
                scores[product_id] += idf * weight
    for product_id, score in scores.items():
        yield ScoredItem(product_id, score)
