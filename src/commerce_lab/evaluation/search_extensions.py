"""Measure opt-in typo recovery and affinity against frozen search baselines."""

import random
from collections import defaultdict
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from statistics import mean
from time import perf_counter_ns

import duckdb

from commerce_lab.data.profiles import TEST_START, VALIDATION_START, WINDOW_END
from commerce_lab.data.repository import load_search_index, read_products
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.search import SearchStrategy
from commerce_lab.evaluation.artifacts import (
    config_hash,
    dataset_artifacts,
    new_run,
    write_json,
)
from commerce_lab.evaluation.relevance import INTENTS, judge, score_ranking

_TYPOS = frozenset({"wireles hedfones", "trvel backpack"})
_STRATEGIES: tuple[SearchStrategy, ...] = (
    "lexical_v1",
    "fuzzy_v1",
    "hybrid_v1",
    "personalized_v1",
)


def evaluate_search_extensions(
    directory: Path,
    profile: str,
    seed: int,
    root: Path,
    *,
    split: str = "test",
    per_template: int = 20,
    k: int = 10,
) -> Path:
    if (
        split not in ("validation", "test")
        or not 1 <= per_template <= 100
        or not 1 <= k <= 100
    ):
        raise ValueError(
            "Use validation/test, 1–100 users per template, and K from 1 to 100"
        )
    index = load_search_index(directory, profile, seed, include_affinity=True)
    version = index.dataset_version
    assert version is not None
    start, end = (
        (TEST_START, WINDOW_END) if split == "test" else (VALIDATION_START, TEST_START)
    )
    products = list(read_products(directory))
    strata: dict[str, set[str | None]] = defaultdict(set)
    with duckdb.connect() as connection:
        for text, user_id in connection.execute(
            """SELECT DISTINCT q.query_text, s.user_id
               FROM read_parquet(?) q JOIN read_parquet(?) s USING (session_id)
               WHERE q.requested_at >= ? AND q.requested_at < ?""",
            [
                str(directory / "queries.parquet"),
                str(directory / "sessions.parquet"),
                start,
                end,
            ],
        ).fetchall():
            query = index.engine.normalize_query(text)
            if query in INTENTS:
                strata[query].add(user_id)
    rng = random.Random(seed)
    cases = [
        (query, user)
        for query, users in sorted(strata.items())
        for user in rng.sample(
            sorted(users, key=lambda value: value or ""), min(len(users), per_template)
        )
    ]
    judgments = {query: judge(query, products) for query in strata}
    filters = SearchFilters(in_stock=True)
    details: list[dict[str, object]] = []
    summary = []
    for strategy in _STRATEGIES:
        for query, user in cases:
            before = perf_counter_ns()
            result = index.engine.rank(
                query, filters, limit=k, strategy=strategy, synthetic_user_id=user
            )
            elapsed = (perf_counter_ns() - before) / 1_000_000
            ids = [hit.item_id for hit in result.hits]
            metrics = score_ranking(ids, judgments[query], k)
            details.append(
                {
                    "strategy": strategy,
                    "query": query,
                    "synthetic_user_id": user,
                    "typo": query in _TYPOS,
                    "cold_start": not index.engine.has_category_history(user),
                    "ndcg": metrics.ndcg,
                    "recall": metrics.recall,
                    "hits": len(ids),
                    "ms": elapsed,
                    "corrections": result.corrections,
                    "positive_judgments": len(judgments[query]),
                }
            )
        all_rows = [row for row in details if row["strategy"] == strategy]
        for label, sample in (
            ("all", all_rows),
            ("typo", [row for row in all_rows if row["typo"]]),
            ("history", [row for row in all_rows if not row["cold_start"]]),
            ("cold_start", [row for row in all_rows if row["cold_start"]]),
        ):
            scores = [
                float(value)
                for row in sample
                if isinstance(value := row["ndcg"], float)
            ]
            recall = [
                float(value)
                for row in sample
                if isinstance(value := row["recall"], float)
            ]
            times = sorted(
                float(value) for row in sample if isinstance(value := row["ms"], float)
            )
            summary.append(
                {
                    "strategy": strategy,
                    "slice": label,
                    "cases": len(sample),
                    "ndcg": mean(scores) if scores else None,
                    "recall": mean(recall) if recall else None,
                    "zero_results": sum(row["hits"] == 0 for row in sample),
                    "unjudged_results": sum(
                        row["positive_judgments"] == 0 and row["hits"] != 0
                        for row in sample
                    ),
                    "p95_ms": times[ceil(len(times) * 0.95) - 1] if times else None,
                }
            )
    config: dict[str, object] = {
        "protocol": "search_extensions_v1",
        "split": split,
        "k": k,
        "per_template": per_template,
        "seed": seed,
        "fit_cutoff_exclusive": VALIDATION_START.isoformat(),
        "holdout_start": start.isoformat(),
        "holdout_end_exclusive": end.isoformat(),
        "index_version": index.version,
    }
    with new_run(dataset_artifacts(root, version) / "search-extensions") as (
        stage,
        destination,
    ):
        write_json(
            stage / "run.json",
            {
                "run_id": destination.name,
                "dataset_version": version,
                "created_at": datetime.now(UTC).isoformat(),
                "source": "synthetic",
                "config": config,
                "config_hash": config_hash(config),
                "metrics": summary,
                "cases": details,
            },
        )
    return destination
