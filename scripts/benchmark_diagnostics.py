"""Measure the opt-in middleware against the default API on identical ASGI requests."""

import argparse
import tempfile
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from fastapi.testclient import TestClient

from commerce_lab.api.app import create_app
from commerce_lab.api.dependencies import Settings
from commerce_lab.evaluation.artifacts import (
    DEFAULT_ARTIFACT_ROOT,
    dataset_artifacts,
    new_run,
    write_json,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACT_ROOT)
    parser.add_argument("--probes", type=int, default=120)
    args = parser.parse_args()
    if args.probes < 2:
        parser.error("Use at least two probes")
    endpoints = ("/health", "/v1/autocomplete?prefix=wire")
    timings: dict[str, list[int]] = {"off": [], "on": []}
    with tempfile.TemporaryDirectory(prefix="commerce-diagnostics-") as directory:
        with (
            TestClient(
                create_app(Settings(event_log=Path(directory) / "off.jsonl"))
            ) as baseline,
            TestClient(
                create_app(
                    Settings(event_log=Path(directory) / "on.jsonl", diagnostics=True)
                )
            ) as enabled,
        ):
            clients = {"off": baseline, "on": enabled}
            for endpoint in endpoints:
                left = baseline.get(endpoint)
                right = enabled.get(endpoint)
                left.raise_for_status()
                right.raise_for_status()
                if left.json() != right.json():
                    raise ValueError("Diagnostics changed the endpoint response")
            version = str(baseline.get("/health").json()["dataset_version"])
            for number in range(args.probes):
                # Cross the request type and variant order to reduce order effects.
                pair = ("off", "on") if number % 4 < 2 else ("on", "off")
                for name in pair:
                    start = perf_counter_ns()
                    response = clients[name].get(endpoints[number % len(endpoints)])
                    timings[name].append(perf_counter_ns() - start)
                    response.raise_for_status()
            observed = sum(
                row["total"] for row in enabled.get("/v1/diagnostics").json()
            )
    if observed != args.probes + len(endpoints):
        raise ValueError("Diagnostics count does not reconcile with requests")
    with new_run(dataset_artifacts(args.artifact_root, version) / "diagnostics") as (
        stage,
        output,
    ):
        write_json(
            stage / "run.json",
            {
                "run_id": output.name,
                "dataset_version": version,
                "created_at": datetime.now(UTC).isoformat(),
                "probes_per_variant": args.probes,
                "equivalent": True,
                "observed_enabled_requests": observed,
                "baseline": "middleware disabled",
                "transport": "in-process ASGI",
                "metrics": {
                    name: {
                        "p50_ms": median(samples) / 1_000_000,
                        "p95_ms": sorted(samples)[ceil(len(samples) * 0.95) - 1]
                        / 1_000_000,
                    }
                    for name, samples in timings.items()
                },
            },
        )
    print(output)


if __name__ == "__main__":
    main()
