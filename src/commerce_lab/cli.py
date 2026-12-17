"""Command-line entry point for the lab's local workflows."""

import argparse
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    """Advertise planned commands and report unavailable operations."""
    parser = argparse.ArgumentParser(
        prog="commerce-lab",
        description="Commerce Discovery Lab command-line interface (M0 scaffold).",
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
        command.add_argument(
            "--profile", choices=("tiny", "demo", "stress"), default="demo"
        )
        if name == "generate":
            command.add_argument("--seed", type=int, default=42)
        if name == "evaluate":
            command.add_argument(
                "--split", choices=("validation", "test"), default="test"
            )

    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    parser.error(f"'{args.command}' is not implemented in Milestone M0")
