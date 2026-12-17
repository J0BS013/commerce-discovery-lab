"""Independent synthetic intent judgments and graded search metrics."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import exp2, log2

from commerce_lab.domain.models import Product

_HEADPHONES = "Bluetooth travel audio"
_KEYBOARD = "Compact mechanical layout"
_HUB = "Multiport laptop adapter"
_GRINDER = "Adjustable burr for home brewing"
_MUG = "Insulated steel drinkware"
_BACKPACK = "Lightweight day pack"
_LANTERN = "Rechargeable tent lighting"

# Descriptions are stable product-type tags in the synthetic generator vocabulary.
INTENTS: dict[str, dict[str, int]] = {
    "wireless headphones": {_HEADPHONES: 3, _KEYBOARD: 1, _LANTERN: 1},
    "wireless": {_HEADPHONES: 2, _KEYBOARD: 2, _LANTERN: 2},
    "usb c hub": {_HUB: 3},
    "wireless keyboard": {_KEYBOARD: 3, _HEADPHONES: 1, _LANTERN: 1},
    "coffee grinder": {_GRINDER: 3},
    "cafe mug": {_MUG: 3},
    "backpack": {_BACKPACK: 3},
    "camping lantern": {_LANTERN: 3},
    "wireles hedfones": {_HEADPHONES: 3},
    "trvel backpack": {_BACKPACK: 3},
    "space telescope": {},
}
JUDGMENT_SOURCE = "synthetic_intent_v1"


def judge(query: str, products: Sequence[Product]) -> dict[str, int]:
    """Return positive judgments for the fixed in-stock evaluation candidate pool."""
    grades = INTENTS[query]
    return {
        product.product_id: grades[product.description]
        for product in products
        if product.in_stock and product.description in grades
    }


@dataclass(frozen=True, slots=True)
class SearchMetrics:
    precision: float
    recall: float | None
    ndcg: float | None
    mrr: float


def _dcg(grades: Sequence[int]) -> float:
    return sum(
        (exp2(grade) - 1) / log2(rank + 1) for rank, grade in enumerate(grades, 1)
    )


def score_ranking(
    ranked: Sequence[str], judgments: Mapping[str, int], k: int
) -> SearchMetrics:
    """Score fixed-length prefixes with unjudged and repeated hits assigned zero gain."""
    if k < 1:
        raise ValueError("K must be positive")
    if any(grade not in (0, 1, 2, 3) for grade in judgments.values()):
        raise ValueError("Judgments must be in the range 0–3")
    seen: set[str] = set()
    gains = []
    for item in ranked[:k]:
        gains.append(0 if item in seen else judgments.get(item, 0))
        seen.add(item)
    matches = sum(grade > 0 for grade in gains)
    relevant = sum(grade > 0 for grade in judgments.values())
    ideal = _dcg(sorted(judgments.values(), reverse=True)[:k])
    first = next((rank for rank, grade in enumerate(gains, 1) if grade > 0), None)
    return SearchMetrics(
        matches / k,
        matches / relevant if relevant else None,
        _dcg(gains) / ideal if ideal else None,
        1 / first if first is not None else 0.0,
    )
