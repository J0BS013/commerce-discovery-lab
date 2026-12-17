"""Token-to-product postings with one term frequency per product and token."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from types import MappingProxyType

from commerce_lab.domain.models import Product
from commerce_lab.domain.tokenizer import DEFAULT_TOKENIZER, Tokenizer


class InvertedIndex:
    """Expected O(n + L + T) build for n products, L characters, and T tokens."""

    def __init__(self, tokenizer: Tokenizer = DEFAULT_TOKENIZER) -> None:
        self._tokenizer = tokenizer
        self._postings: dict[str, dict[str, int]] = {}

    def build(self, products: Iterable[Product]) -> None:
        """Replace the index after a successful build; reject duplicate product IDs."""
        postings: dict[str, dict[str, int]] = defaultdict(dict)
        seen: set[str] = set()
        for product in products:
            if product.product_id in seen:
                raise ValueError(f"Duplicate product ID: {product.product_id}")
            seen.add(product.product_id)
            counts = Counter(self._tokenizer.tokenize(product.search_text()))
            for token, frequency in counts.items():
                postings[token][product.product_id] = frequency
        self._postings = postings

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
