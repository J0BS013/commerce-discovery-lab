"""Command-line entry point for the lab's local workflows."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from commerce_lab.data.generator import generate_snapshot
from commerce_lab.data.manifest import (
    DEFAULT_DATA_ROOT,
    snapshot_path,
    validate_snapshot,
)
from commerce_lab.data.profiles import PROFILES
from commerce_lab.data.repository import read_products
from commerce_lab.engine.search import SearchEngine


def main(argv: Sequence[str] | None = None) -> int:
    """Run local data and retrieval workflows."""
    parser = argparse.ArgumentParser(
        prog="commerce-lab",
        description="Commerce Discovery Lab command-line interface.",
    )
    commands = parser.add_subparsers(dest="command")

    for name, description in (
        ("generate", "Generate a synthetic dataset"),
        ("build-index", "Build the retrieval index"),
        ("evaluate", "Evaluate offline ranking quality"),
        ("benchmark", "Measure algorithm performance"),
        ("analytics-refresh", "Refresh local analytical models"),
    ):
        command = commands.add_parser(name, help=description, description=description)
        command.add_argument("--profile", choices=tuple(PROFILES), default="demo")
        if name in ("generate", "build-index"):
            command.add_argument("--seed", type=int, default=42)
            command.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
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
        if args.command == "build-index":
            directory = snapshot_path(args.data_root, args.profile, args.seed)
            if not directory.is_dir():
                parser.error(
                    f"Snapshot missing at {directory}. Run generate with the same options."
                )
            manifest = validate_snapshot(directory, args.profile, args.seed)
            engine = SearchEngine(read_products(directory))
            print(
                f"Built in-memory index: {engine.product_count} products, {engine.term_count} terms "
                f"(dataset {manifest['dataset_version']})"
            )
            return 0
    except (OSError, ValueError) as error:
        parser.error(str(error))
    parser.error(f"'{args.command}' is not implemented in Milestone M1")
