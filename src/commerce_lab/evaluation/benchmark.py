"""Reproducible, equivalence-gated latency and allocation comparisons."""

import os
import platform
import random
import subprocess
import tracemalloc
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import Literal

import psutil

from commerce_lab.data.manifest import validate_snapshot
from commerce_lab.data.repository import read_products, read_training_queries
from commerce_lab.engine.autocomplete import Autocomplete, Suggestion, term_frequencies
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.search import SearchEngine
from commerce_lab.engine.service import SearchIndex, SearchService
from commerce_lab.evaluation.artifacts import (
    config_hash,
    dataset_artifacts,
    new_run,
    write_json,
)
from commerce_lab.structures.topk import ScoredItem, TopKSelector

_QUERIES = (
    ("headphones", "wireless headphones", SearchFilters(in_stock=True)),
    ("ambiguous", "wireless", SearchFilters()),
    (
        "filtered",
        "cafe mug",
        SearchFilters(categories=frozenset({"kitchen"}), max_price_cents=5000),
    ),
    ("model", "X019", SearchFilters()),
    ("typo", "trvel backpack", SearchFilters(in_stock=True)),
    ("miss", "space telescope", SearchFilters()),
    ("empty", "", SearchFilters()),
)
_PREFIXES = ("wire", "ca", "usb", "x01", "tra", "zzz", "")
Phase = Literal["cold", "warm"]


@dataclass(frozen=True, slots=True)
class Variant:
    name: str
    run: Callable[[int], object]
    build_ms: float | None = None
    reset: Callable[[], None] | None = None


def assert_equivalent(left: Variant, right: Variant, cases: Sequence[int]) -> None:
    for case in cases:
        if left.run(case) != right.run(case):
            raise ValueError(
                f"Benchmark equivalence failed: {left.name} vs {right.name}, case {case}"
            )


def _stats(samples: list[int]) -> dict[str, float]:
    values = sorted(samples)
    return {
        "p50_ms": median(values) / 1_000_000,
        "p95_ms": values[ceil(len(values) * 0.95) - 1] / 1_000_000,
        "p99_ms": values[ceil(len(values) * 0.99) - 1] / 1_000_000,
    }


def _measure(
    variant: Variant,
    schedule: Sequence[int],
    repeats: int,
    phase: Phase,
    labels: Sequence[str],
) -> dict[str, object]:
    cases = tuple(dict.fromkeys(schedule))
    if phase == "warm":
        for case in cases:
            variant.run(case)
    samples: list[int] = []
    by_case: dict[int, list[int]] = defaultdict(list)
    for _ in range(repeats):
        for case in schedule:
            if phase == "cold" and variant.reset is not None:
                variant.reset()
            before = perf_counter_ns()
            variant.run(case)
            elapsed = perf_counter_ns() - before
            samples.append(elapsed)
            by_case[case].append(elapsed)
    # Allocation is sampled in a distinct, untimed pass over the case classes.
    peak = 0
    for case in cases:
        if phase == "cold" and variant.reset is not None:
            variant.reset()
        tracemalloc.start()
        try:
            variant.run(case)
            peak = max(peak, tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    return {
        "strategy": variant.name,
        "phase": phase,
        "samples": len(samples),
        "repeats": repeats,
        **_stats(samples),
        "peak_memory_bytes": peak,
        "build_ms": variant.build_ms,
        "cases": {
            labels[case]: {"samples": len(series), **_stats(series)}
            for case, series in by_case.items()
        },
    }


def _hardware() -> dict[str, object]:
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        revision = None
    return {
        "cpu": platform.processor() or platform.machine(),
        "logical_cpus": os.cpu_count(),
        "ram_bytes": psutil.virtual_memory().total,
        "os": platform.platform(),
        "python": platform.python_version(),
        "commit": revision,
    }


def benchmark(
    directory: Path,
    profile: str,
    seed: int,
    root: Path,
    *,
    probes: int = 100,
    repeats: int = 3,
    k: int = 10,
) -> Path:
    if probes < 1 or repeats < 1 or not 1 <= k <= 20:
        raise ValueError(
            "Benchmark requires positive probes/repeats and K between 1 and 20"
        )
    if profile == "demo" and (probes < 100 or repeats < 2):
        raise ValueError(
            "The demo benchmark requires at least 100 probes and two repeats"
        )
    version = str(validate_snapshot(directory, profile, seed)["dataset_version"])
    products = list(read_products(directory))
    training = list(read_training_queries(directory))
    before = perf_counter_ns()
    engine = SearchEngine(products)
    catalog_build_ms = (perf_counter_ns() - before) / 1_000_000
    before = perf_counter_ns()
    documents = list(engine.document_frequencies())
    index_build_ms = (perf_counter_ns() - before) / 1_000_000
    before = perf_counter_ns()
    autocomplete = Autocomplete(documents, training, engine.normalize_query)
    trie_build_ms = (perf_counter_ns() - before) / 1_000_000
    before = perf_counter_ns()
    frequencies = term_frequencies(documents, training, engine.normalize_query)
    scan_build_ms = (perf_counter_ns() - before) / 1_000_000
    index = SearchIndex(f"benchmark-v1-{version}", engine, autocomplete)
    uncached, cached = SearchService(index, 0), SearchService(index, 128)
    rng = random.Random(seed)
    scoring_rows = [
        (
            ScoredItem(product.product_id, rng.randrange(25)),
            ScoredItem(product.product_id, 1),
        )
        for product in products
    ]
    scored_cases = tuple(zip(*scoring_rows, strict=True)) if scoring_rows else ((), ())

    def retrieve(case: int, strategy: Literal["naive", "indexed"]) -> object:
        _, query, filters = _QUERIES[case]
        return engine.search(query, filters, strategy=strategy)

    def scan(case: int) -> tuple[Suggestion, ...]:
        prefix = engine.normalize_query(_PREFIXES[case])
        matches = sorted(
            (
                Suggestion(term, score)
                for term, score in frequencies.items()
                if prefix and term.startswith(prefix)
            ),
            key=lambda item: (-item.score, item.term),
        )
        return tuple(matches[:k])

    def rank(case: int, service: SearchService) -> object:
        _, query, filters = _QUERIES[case]
        return service.rank(query, filters, limit=k)

    pairs = (
        (
            "retrieval",
            [label for label, _, _ in _QUERIES],
            Variant("naive", lambda case: retrieve(case, "naive"), catalog_build_ms),
            Variant(
                "indexed",
                lambda case: retrieve(case, "indexed"),
                catalog_build_ms + index_build_ms,
            ),
        ),
        (
            "top_k",
            ["mixed_scores", "equal_scores"],
            Variant(
                "full_sort",
                lambda case: tuple(
                    sorted(
                        scored_cases[case], key=lambda hit: (-hit.score, hit.item_id)
                    )[:k]
                ),
            ),
            Variant("heap", lambda case: TopKSelector.select(scored_cases[case], k)),
        ),
        (
            "autocomplete",
            [prefix or "(empty)" for prefix in _PREFIXES],
            Variant("term_scan", scan, scan_build_ms),
            Variant(
                "trie",
                lambda case: autocomplete.suggest(_PREFIXES[case], k),
                trie_build_ms,
            ),
        ),
        (
            "rank_cache",
            [label for label, _, _ in _QUERIES],
            Variant("off", lambda case: rank(case, uncached)),
            Variant(
                "lru",
                lambda case: rank(case, cached),
                reset=lambda: cached.replace_index(index),
            ),
        ),
    )
    for _, labels, left, right in pairs:
        assert_equivalent(left, right, tuple(range(len(labels))))

    rows = []
    schedules = {}
    for operation, labels, left, right in pairs:
        schedule = [case % len(labels) for case in range(probes)]
        rng.shuffle(schedule)
        schedules[operation] = schedule
        for variant in (left, right):
            if variant.reset is not None:
                variant.reset()
            for phase in ("cold", "warm"):
                rows.append(
                    {
                        "operation": operation,
                        "size": len(products),
                        "equivalent": True,
                        **_measure(variant, schedule, repeats, phase, labels),
                    }
                )
    configuration: dict[str, object] = {
        "protocol": "benchmark_v1",
        "k": k,
        "probes_per_repeat": probes,
        "repeats": repeats,
        "index_version": index.version,
        "schedules": schedules,
        "queries": [
            {
                "case": name,
                "query": query,
                "categories": sorted(filters.categories),
                "min_price_cents": filters.min_price_cents,
                "max_price_cents": filters.max_price_cents,
                "in_stock": filters.in_stock,
            }
            for name, query, filters in _QUERIES
        ],
        "prefixes": _PREFIXES,
        "cold_policy": "No per-series warmup; reset LRU before each cold request. Not an OS cold start.",
        "allocation_policy": "Peak Python allocations in an untimed pass by case; prepared indexes excluded.",
    }
    with new_run(dataset_artifacts(root, version) / "benchmark") as (
        stage,
        destination,
    ):
        write_json(
            stage / "run.json",
            {
                "run_id": destination.name,
                "dataset_version": version,
                "seed": seed,
                "profile": profile,
                "created_at": datetime.now(UTC).isoformat(),
                "config": configuration,
                "config_hash": config_hash(configuration),
                "hardware": _hardware(),
                "metrics": rows,
            },
        )
    return destination
