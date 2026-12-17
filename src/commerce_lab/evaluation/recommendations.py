"""Chronological next-purchase cases and recommendation metrics."""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby


@dataclass(frozen=True, slots=True)
class Activity:
    session_id: str
    user_id: str | None
    timestamp: datetime
    kind: str
    product_id: str | None


@dataclass(frozen=True, slots=True)
class RecommendationCase:
    session_id: str
    anchor: str
    timestamp: datetime
    excluded: frozenset[str]
    positives: frozenset[str]


def next_purchase_cases(
    activity: Iterable[Activity],
    start: datetime,
    stop: datetime,
    eligible: frozenset[str],
) -> Iterator[RecommendationCase]:
    """Use first clicks and future purchases in complete, ordered held-out sessions."""
    history: dict[str, set[str]] = defaultdict(set)
    for session_id, events in groupby(activity, key=lambda event: event.session_id):
        session = list(events)
        if session[0].timestamp >= stop:
            break
        user = session[0].user_id
        seen = history[user] if user is not None else set()
        anchor = next(
            (
                event
                for event in session
                if event.kind == "click" and event.product_id is not None
            ),
            None,
        )
        purchases = [
            event
            for event in session
            if event.kind == "purchase" and event.product_id is not None
        ]
        if (
            anchor is not None
            and anchor.product_id is not None
            and start <= session[0].timestamp <= session[-1].timestamp < stop
        ):
            excluded = frozenset(seen | {anchor.product_id})
            positives = frozenset(
                event.product_id
                for event in purchases
                if event.product_id is not None
                and anchor.timestamp < event.timestamp
                and event.product_id in eligible
                and event.product_id not in excluded
            )
            if positives:
                yield RecommendationCase(
                    session_id, anchor.product_id, anchor.timestamp, excluded, positives
                )
        if user is not None:
            seen.update(
                event.product_id
                for event in purchases
                if event.product_id is not None and event.timestamp < stop
            )


def score_recommendations(
    ranked: Sequence[str],
    positives: frozenset[str],
    categories: Mapping[str, str],
    k: int,
) -> tuple[float, float, float]:
    """Return hit rate, recall and distinct-category share for one eligible case."""
    if k < 1 or not positives:
        raise ValueError(
            "Recommendation metrics require a positive K and positive items"
        )
    items = set(ranked[:k])
    found = len(items & positives)
    diversity = len({categories[item] for item in items}) / len(items) if items else 0.0
    return float(found > 0), found / len(positives), diversity
