"""Score frozen search and recommendation models on one temporal holdout."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq

from commerce_lab.data.manifest import validate_snapshot
from commerce_lab.data.profiles import TEST_START, VALIDATION_START, WINDOW_END
from commerce_lab.data.repository import (
    prepare_search_index,
    read_products,
    read_training_baskets,
)
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.recommendations import (
    RecommendationEngine,
    RecommendationStrategy,
)
from commerce_lab.engine.search import SEARCH_STRATEGIES
from commerce_lab.evaluation.artifacts import (
    config_hash,
    dataset_artifacts,
    new_run,
    write_json,
)
from commerce_lab.evaluation.recommendations import (
    Activity,
    next_purchase_cases,
    score_recommendations,
)
from commerce_lab.evaluation.relevance import (
    INTENTS,
    JUDGMENT_SOURCE,
    judge,
    score_ranking,
)

Split = Literal["validation", "test"]
RECOMMENDATION_STRATEGIES: tuple[RecommendationStrategy, ...] = (
    "category_popularity_v1",
    "cooccurrence_v1",
)
_QRELS = pa.schema(
    [
        ("eval_query_id", pa.string()),
        ("query_text", pa.string()),
        ("product_id", pa.string()),
        ("relevance", pa.int8()),
        ("judgment_source", pa.string()),
        ("split", pa.string()),
    ]
)


def _rows(path: Path, columns: list[str]) -> Iterator[dict[str, Any]]:
    with pq.ParquetFile(path) as file:
        for batch in file.iter_batches(columns=columns):
            yield from batch.to_pylist()


def _macro(values: list[float | None]) -> float | None:
    measured = [value for value in values if value is not None]
    return mean(measured) if measured else None


def evaluate(
    directory: Path,
    profile: str,
    seed: int,
    split: Split,
    ks: tuple[int, ...],
    root: Path,
) -> Path:
    if not ks or min(ks) < 1 or max(ks) > 50 or len(ks) != len(set(ks)):
        raise ValueError("K values must be distinct integers between 1 and 50")
    if split not in ("validation", "test"):
        raise ValueError("Choose validation or test")
    start, stop = (
        (VALIDATION_START, TEST_START)
        if split == "validation"
        else (TEST_START, WINDOW_END)
    )
    version = str(validate_snapshot(directory, profile, seed)["dataset_version"])
    products = list(read_products(directory))
    counts: Counter[str] = Counter()

    def training() -> Iterator[tuple[str, ...]]:
        for basket in read_training_baskets(directory):
            counts.update(basket)
            yield basket

    recommender = RecommendationEngine(products, training())
    index = prepare_search_index(directory, version, products, counts)
    query_texts = {
        index.engine.normalize_query(row["query_text"])
        for row in _rows(directory / "queries.parquet", ["query_text", "requested_at"])
        if start <= row["requested_at"] < stop
    }
    cases = [
        (f"{split}_{number:03d}", query, judge(query, products))
        for number, query in enumerate(sorted(query_texts & INTENTS.keys()), 1)
    ]
    qrels = [
        {
            "eval_query_id": case_id,
            "query_text": query,
            "product_id": item,
            "relevance": grade,
            "judgment_source": JUDGMENT_SOURCE,
            "split": split,
        }
        for case_id, query, judgments in cases
        for item, grade in sorted(judgments.items())
    ]
    detail = []
    summaries: list[dict[str, object]] = []
    for strategy in SEARCH_STRATEGIES:
        results = [
            index.engine.rank(
                query, SearchFilters(in_stock=True), limit=max(ks), strategy=strategy
            )
            for _, query, _ in cases
        ]
        for k in ks:
            scores = [
                score_ranking([hit.item_id for hit in result.hits], grades, k)
                for (_, _, grades), result in zip(cases, results, strict=True)
            ]
            for (case_id, query, grades), result, metrics in zip(
                cases, results, scores, strict=True
            ):
                detail.append(
                    {
                        "eval_query_id": case_id,
                        "query_text": query,
                        "strategy": strategy,
                        "k": k,
                        "relevant": len(grades),
                        "total_candidates": result.total_candidates,
                        "results": [
                            dict(
                                product_id=hit.item_id,
                                score=hit.score,
                                relevance=grades.get(hit.item_id, 0),
                            )
                            for hit in result.hits[:k]
                        ],
                        **asdict(metrics),
                    }
                )
            summaries.append(
                {
                    "task": "search",
                    "strategy": strategy,
                    "k": k,
                    "cases": len(cases),
                    "no_relevant": sum(not grades for _, _, grades in cases),
                    "zero_results": sum(not result.hits for result in results),
                    "judged_case_coverage": _macro(
                        [float(bool(grades)) for _, _, grades in cases]
                    ),
                    **{
                        name: _macro([getattr(score, name) for score in scores])
                        for name in ("precision", "recall", "ndcg", "mrr")
                    },
                }
            )
    categories = {
        product.product_id: product.category for product in products if product.in_stock
    }
    activity = (
        Activity(
            row["session_id"],
            row["user_id"],
            row["timestamp"],
            row["event_type"],
            row["product_id"],
        )
        for row in _rows(
            directory / "events.parquet",
            ["session_id", "user_id", "timestamp", "event_type", "product_id"],
        )
    )
    rec_cases = list(next_purchase_cases(activity, start, stop, frozenset(categories)))
    recommendation_detail = []
    for rec_strategy in RECOMMENDATION_STRATEGIES:
        rec_rankings = [
            [
                hit.product_id
                for hit in recommender.recommend(
                    case.anchor,
                    strategy=rec_strategy,
                    limit=max(ks),
                    exclude_ids=case.excluded,
                ).hits
            ]
            for case in rec_cases
        ]
        for k in ks:
            rec_scores = [
                score_recommendations(ranked, case.positives, categories, k)
                for case, ranked in zip(rec_cases, rec_rankings, strict=True)
            ]
            for case, ranked, (hit_rate, recall, diversity) in zip(
                rec_cases, rec_rankings, rec_scores, strict=True
            ):
                recommendation_detail.append(
                    {
                        "session_id": case.session_id,
                        "anchor": case.anchor,
                        "strategy": rec_strategy,
                        "k": k,
                        "positives": sorted(case.positives),
                        "results": ranked[:k],
                        "hit_rate": hit_rate,
                        "recall": recall,
                        "category_diversity": diversity,
                    }
                )
            covered = {item for ranking in rec_rankings for item in ranking[:k]}
            summaries.append(
                {
                    "task": "recommendations",
                    "strategy": rec_strategy,
                    "k": k,
                    "cases": len(rec_cases),
                    "hit_rate": _macro([score[0] for score in rec_scores]),
                    "recall": _macro([score[1] for score in rec_scores]),
                    "category_diversity": _macro([score[2] for score in rec_scores]),
                    "catalog_coverage": len(covered) / len(categories)
                    if categories and rec_cases
                    else None,
                }
            )

    configuration: dict[str, object] = {
        "protocol": "offline_v1",
        "judgment_source": JUDGMENT_SOURCE,
        "k": ks,
        "fit_cutoff_exclusive": VALIDATION_START.isoformat(),
        "holdout_start": start.isoformat(),
        "holdout_end_exclusive": stop.isoformat(),
        "filters": {"in_stock": True},
        "index_version": index.version,
        "hybrid_weights": [0.8, 0.2],
        "bm25": {"k1": 1.2, "b": 0.75},
    }
    with new_run(dataset_artifacts(root, version) / "evaluation") as (
        stage,
        destination,
    ):
        pq.write_table(
            pa.Table.from_pylist(qrels, schema=_QRELS), stage / "qrels.parquet"
        )
        write_json(
            stage / "run.json",
            {
                "run_id": destination.name,
                "dataset_version": version,
                "seed": seed,
                "split": split,
                "created_at": datetime.now(UTC).isoformat(),
                "config": configuration,
                "config_hash": config_hash(configuration),
                "profile": profile,
                "unjudged_query_templates": sorted(query_texts - INTENTS.keys()),
                "metrics": summaries,
                "search_cases": detail,
                "recommendation_cases": recommendation_detail,
            },
        )
    return destination
