"""Token-to-product postings with one term frequency per product and token."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from types import MappingProxyType

from commerce_lab.domain.models import Product
from commerce_lab.domain.tokenizer import DEFAULT_TOKENIZER, Tokenizer


class InvertedIndex:
    """Expected O(n + L + T) build for n products, L characters, and T tokens."""

    def __init__(self, tokenizer: Tokenizer = DEFAULT_TOKENIZER) -> None:
        self._tokenizer = tokenizer
        self._postings: dict[str, dict[str, int]] = {}
        self._lengths: dict[str, int] = {}
        self._average_length = 0.0

    def build(self, products: Iterable[Product]) -> None:
        """Replace the index after a successful build; reject duplicate product IDs."""
        postings: dict[str, dict[str, int]] = defaultdict(dict)
        lengths: dict[str, int] = {}
        for product in products:
            if product.product_id in lengths:
                raise ValueError(f"Duplicate product ID: {product.product_id}")
            tokens = self._tokenizer.tokenize(product.search_text())
            lengths[product.product_id] = len(tokens)
            counts = Counter(tokens)
            for token, frequency in counts.items():
                postings[token][product.product_id] = frequency
        self._postings = postings
        self._lengths = lengths
        self._average_length = sum(lengths.values()) / len(lengths) if lengths else 0.0

    def postings(self, token: str) -> Mapping[str, int]:
        """Return read-only postings for one normalized token."""
        return MappingProxyType(self._postings.get(token, {}))

    def candidates(self, tokens: Iterable[str]) -> set[str]:
        """Union postings in expected O(q + P) time for q tokens and P accessed postings."""
        candidates: set[str] = set()
        for token in set(tokens):
            candidates.update(self._postings.get(token, {}))
        return candidates

    @property
    def term_count(self) -> int:
        return len(self._postings)

    @property
    def document_count(self) -> int:
        return len(self._lengths)

    @property
    def average_length(self) -> float:
        return self._average_length

    def document_length(self, product_id: str) -> int:
        return self._lengths[product_id]

    def document_frequencies(self) -> Iterator[tuple[str, int]]:
        """Yield each catalog term and the number of products containing it."""
        for token, postings in self._postings.items():
            yield token, len(postings)
