"""Command-line entry point for the lab's local workflows."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from duckdb import Error as DatabaseError
from filelock import Timeout

from commerce_lab.analytics.warehouse import refresh_analytics
from commerce_lab.data.generator import generate_snapshot
from commerce_lab.data.manifest import (
    DEFAULT_DATA_ROOT,
    resolve_snapshot_path,
)
from commerce_lab.data.profiles import PROFILES
from commerce_lab.data.repository import load_recommendation_engine, load_search_index
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.recommendations import UnknownProductError
from commerce_lab.engine.search import EXPERIMENTAL_SEARCH_STRATEGIES, SEARCH_STRATEGIES
from commerce_lab.engine.service import SearchService
from commerce_lab.evaluation.artifacts import DEFAULT_ARTIFACT_ROOT
from commerce_lab.evaluation.benchmark import benchmark
from commerce_lab.evaluation.experiment import simulate_experiment
from commerce_lab.evaluation.run import evaluate
from commerce_lab.evaluation.search_extensions import evaluate_search_extensions


def main(argv: Sequence[str] | None = None) -> int:
    """Run local data, search, and recommendation workflows."""
    parser = argparse.ArgumentParser(
        prog="commerce-lab",
        description="Commerce Discovery Lab command-line interface.",
    )
    commands = parser.add_subparsers(dest="command")

    for name, description in (
        ("generate", "Generate a synthetic dataset"),
        ("build-index", "Build the retrieval index"),
        ("search", "Rank products by BM25"),
        ("autocomplete", "Suggest catalog terms and training queries"),
        ("recommend", "Recommend products from training purchase baskets"),
        ("evaluate", "Evaluate offline ranking quality"),
        ("benchmark", "Measure algorithm performance"),
        ("analytics-refresh", "Refresh local analytical models"),
        ("experiment", "Simulate a user-randomized lexical versus hybrid experiment"),
        ("evaluate-extensions", "Compare opt-in search strategies on a holdout"),
    ):
        command = commands.add_parser(name, help=description, description=description)
        command.add_argument("--profile", choices=tuple(PROFILES), default="demo")
        command.add_argument("--seed", type=int, default=42)
        command.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
        if name in (
            "evaluate",
            "benchmark",
            "analytics-refresh",
            "experiment",
            "evaluate-extensions",
        ):
            command.add_argument(
                "--artifact-root", type=Path, default=DEFAULT_ARTIFACT_ROOT
            )
        if name in ("search", "autocomplete"):
            command.add_argument(
                "text", metavar="QUERY" if name == "search" else "PREFIX"
            )
            command.add_argument("--limit", type=int, default=10)
        if name == "recommend":
            command.add_argument("product_id")
            command.add_argument("--limit", type=int, default=10)
            command.add_argument(
                "--strategy",
                choices=("cooccurrence_v1", "category_popularity_v1"),
                default="cooccurrence_v1",
            )
        if name == "search":
            command.add_argument(
                "--strategy",
                choices=(*SEARCH_STRATEGIES, *EXPERIMENTAL_SEARCH_STRATEGIES),
                default="lexical_v1",
            )
            command.add_argument("--synthetic-user-id")
            command.add_argument("--category", action="append", default=[])
            command.add_argument("--min-price-cents", type=int)
            command.add_argument("--max-price-cents", type=int)
            command.add_argument("--in-stock", action=argparse.BooleanOptionalAction)
        if name == "evaluate":
            command.add_argument(
                "--split", choices=("validation", "test"), default="test"
            )
            command.add_argument("--k", type=int, nargs="+", default=(5, 10))
        if name == "benchmark":
            command.add_argument("--probes", type=int, default=100)
            command.add_argument("--repeats", type=int, default=3)
            command.add_argument("--k", type=int, default=10)
        if name == "analytics-refresh":
            command.add_argument("--event-log", type=Path, action="append")
        if name == "experiment":
            command.add_argument("--experiment-id", default="lexical-hybrid-v1")
            command.add_argument("--salt", default="commerce-lab-public-simulation")
        if name == "evaluate-extensions":
            command.add_argument(
                "--split", choices=("validation", "test"), default="test"
            )
            command.add_argument("--per-template", type=int, default=20)
            command.add_argument("--k", type=int, default=10)

    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    try:
        if args.command == "generate":
            directory = generate_snapshot(args.profile, args.seed, args.data_root)
            print(f"Synthetic snapshot: {directory}")
            return 0
        if args.command in (
            "evaluate",
            "benchmark",
            "analytics-refresh",
            "experiment",
            "evaluate-extensions",
        ):
            directory = resolve_snapshot_path(args.data_root, args.profile, args.seed)
            if args.command == "evaluate":
                run = evaluate(
                    directory,
                    args.profile,
                    args.seed,
                    args.split,
                    tuple(args.k),
                    args.artifact_root,
                )
            elif args.command == "benchmark":
                run = benchmark(
                    directory,
                    args.profile,
                    args.seed,
                    args.artifact_root,
                    probes=args.probes,
                    repeats=args.repeats,
                    k=args.k,
                )
            elif args.command == "experiment":
                run = simulate_experiment(
                    directory,
                    args.profile,
                    args.seed,
                    args.artifact_root,
                    experiment_id=args.experiment_id,
                    salt=args.salt,
                )
            elif args.command == "evaluate-extensions":
                run = evaluate_search_extensions(
                    directory,
                    args.profile,
                    args.seed,
                    args.artifact_root,
                    split=args.split,
                    per_template=args.per_template,
                    k=args.k,
                )
            else:
                logs = args.event_log or [args.artifact_root / "demo" / "events.jsonl"]
                run = refresh_analytics(
                    directory, args.profile, args.seed, args.artifact_root, logs
                )
            print(run)
            return 0
        if args.command in ("build-index", "search", "autocomplete", "recommend"):
            directory = resolve_snapshot_path(args.data_root, args.profile, args.seed)
            if args.command == "recommend":
                recommender = load_recommendation_engine(
                    directory, args.profile, args.seed
                )
                recommendations = recommender.recommend(
                    args.product_id, strategy=args.strategy, limit=args.limit
                )
                print(json.dumps(asdict(recommendations), allow_nan=False))
                return 0
            index = load_search_index(
                directory,
                args.profile,
                args.seed,
                include_affinity=args.command == "search"
                and args.strategy == "personalized_v1",
            )
            if args.command == "build-index":
                engine = index.engine
                print(
                    f"Built in-memory index: {engine.product_count} products, {engine.term_count} terms "
                    f"({index.version})"
                )
                return 0
            service = SearchService(index)
            if args.command == "autocomplete":
                suggestions = service.suggest(args.text, args.limit)
                print(
                    json.dumps({"suggestions": [asdict(item) for item in suggestions]})
                )
                return 0
            filters = SearchFilters(
                categories=frozenset(args.category),
                min_price_cents=args.min_price_cents,
                max_price_cents=args.max_price_cents,
                in_stock=args.in_stock,
            )
            if args.synthetic_user_id and args.strategy != "personalized_v1":
                parser.error("--synthetic-user-id requires --strategy personalized_v1")
            result = service.rank(
                args.text,
                filters,
                limit=args.limit,
                strategy=args.strategy,
                synthetic_user_id=args.synthetic_user_id,
            )
            print(json.dumps(asdict(result), allow_nan=False))
            return 0
    except UnknownProductError as error:
        parser.error(f"Unknown product ID: {error}")
    except (OSError, Timeout, ValueError, DatabaseError) as error:
        parser.error(str(error))
    parser.error(f"Unknown command: {args.command}")
