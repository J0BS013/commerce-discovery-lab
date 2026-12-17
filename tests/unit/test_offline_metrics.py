from datetime import UTC, datetime, timedelta

import pytest

from commerce_lab.evaluation.benchmark import Variant, assert_equivalent
from commerce_lab.evaluation.recommendations import (
    Activity,
    next_purchase_cases,
    score_recommendations,
)
from commerce_lab.evaluation.relevance import SearchMetrics, score_ranking


def test_rank_metrics_against_manual_data() -> None:
    perfect = score_ranking(["a", "b", "c"], {"a": 3, "b": 1}, 2)
    assert perfect == SearchMetrics(1, 1, 1, 1)
    inverted = score_ranking(["b", "a"], {"a": 3, "b": 1}, 2)
    assert inverted.recall == 1 and inverted.ndcg == pytest.approx(0.7098097414)
    short = score_ranking(["unknown", "b", "b"], {"a": 3, "b": 1}, 5)
    assert short.precision == 0.2 and short.recall == short.mrr == 0.5
    assert score_ranking([], {}, 5) == SearchMetrics(0, None, None, 0)
    assert score_ranking([], {"a": 1}, 5) == SearchMetrics(0, 0, 0, 0)
    with pytest.raises(ValueError, match="0–3"):
        score_ranking(["a"], {"a": 4}, 5)


def test_recommendation_cases_freeze_time_and_exclude_known_purchases() -> None:
    start = datetime(2025, 1, 20, tzinfo=UTC)
    stop = start + timedelta(days=1)
    items = frozenset({"a", "b", "c"})
    activity = [
        Activity("old", "u", start - timedelta(seconds=1), "purchase", "b"),
        Activity("valid", "u", start, "click", "a"),
        Activity("valid", "u", start + timedelta(seconds=1), "purchase", "b"),
        Activity("valid", "u", start + timedelta(seconds=2), "purchase", "c"),
        Activity("crossing", "u", stop - timedelta(seconds=1), "click", "b"),
        Activity("crossing", "u", stop, "purchase", "a"),
        Activity("later", "u", stop + timedelta(seconds=1), "click", "a"),
    ]
    [case] = list(next_purchase_cases(activity, start, stop, items))
    assert case.excluded == {"a", "b"}
    assert case.positives == {"c"}
    assert score_recommendations(["c"], case.positives, {"c": "outdoors"}, 5) == (
        1,
        1,
        1,
    )
    assert score_recommendations([], case.positives, {}, 5) == (0, 0, 0)


def test_benchmark_rejects_non_equivalent_candidates() -> None:
    left = Variant("left", lambda case: {case})
    assert_equivalent(left, Variant("same", lambda case: {case}), [1, 2])
    with pytest.raises(ValueError, match="equivalence failed"):
        assert_equivalent(left, Variant("different", lambda case: {case + 1}), [1, 2])
