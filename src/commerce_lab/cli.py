"""Command-line entry point for the lab's local workflows."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from commerce_lab.data.generator import generate_snapshot
from commerce_lab.data.manifest import (
    DEFAULT_DATA_ROOT,
    snapshot_path,
)
from commerce_lab.data.profiles import PROFILES
from commerce_lab.data.repository import load_recommendation_engine, load_search_index
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.recommendations import UnknownProductError
from commerce_lab.engine.service import SearchService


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
    ):
        command = commands.add_parser(name, help=description, description=description)
        command.add_argument("--profile", choices=tuple(PROFILES), default="demo")
        if name in ("generate", "build-index", "search", "autocomplete", "recommend"):
            command.add_argument("--seed", type=int, default=42)
            command.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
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
            command.add_argument("--category", action="append", default=[])
            command.add_argument("--min-price-cents", type=int)
            command.add_argument("--max-price-cents", type=int)
            command.add_argument("--in-stock", action=argparse.BooleanOptionalAction)
        if name == "evaluate":
            command.add_argument(
                "--split", choices=("validation", "test"), default="test"
            )

    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    try:
        if args.command == "generate":
            directory = generate_snapshot(args.profile, args.seed, args.data_root)
            print(f"Synthetic snapshot: {directory}")
            return 0
        if args.command in ("build-index", "search", "autocomplete", "recommend"):
            directory = snapshot_path(args.data_root, args.profile, args.seed)
            if not directory.is_dir():
                previous = snapshot_path(
                    args.data_root, args.profile, args.seed, generator_version=1
                )
                if not previous.is_dir():
                    parser.error(
                        f"Snapshot missing at {directory}. Run generate with the same options."
                    )
                directory = previous
            if args.command == "recommend":
                recommender = load_recommendation_engine(
                    directory, args.profile, args.seed
                )
                recommendations = recommender.recommend(
                    args.product_id, strategy=args.strategy, limit=args.limit
                )
                print(json.dumps(asdict(recommendations), allow_nan=False))
                return 0
            index = load_search_index(directory, args.profile, args.seed)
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
            result = service.rank(args.text, filters, limit=args.limit)
            print(json.dumps(asdict(result), allow_nan=False))
            return 0
    except UnknownProductError as error:
        parser.error(f"Unknown product ID: {error}")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    parser.error(f"'{args.command}' is not implemented in Milestone M3")
