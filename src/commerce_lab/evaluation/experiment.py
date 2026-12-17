"""Fixed-window, user-randomized lexical versus hybrid experiment simulation."""

import json
import random
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import ceil, erfc, sqrt
from pathlib import Path
from statistics import NormalDist
from time import perf_counter_ns
from typing import Literal

import pyarrow.parquet as pq

from commerce_lab.data.repository import load_search_index, read_products
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.evaluation.artifacts import (
    config_hash,
    dataset_artifacts,
    new_run,
    write_json,
)
from commerce_lab.evaluation.relevance import INTENTS, judge

Arm = Literal["control", "treatment"]
_ARMS: tuple[Arm, ...] = ("control", "treatment")
_STRATEGY = {"control": "lexical_v1", "treatment": "hybrid_v1"}
_START = datetime(2025, 2, 1, tzinfo=UTC)
_WINDOW_DAYS = 7
_BASELINE = 0.08
_MDE = 0.02
_ALPHA = 0.05
_POWER = 0.8
_TOP = 5
_Z = NormalDist().inv_cdf(1 - _ALPHA / 2)


def _digest(*parts: object) -> bytes:
    return sha256(
        json.dumps(parts, separators=(",", ":"), ensure_ascii=False).encode()
    ).digest()


def assign(user_id: str, experiment_id: str, salt: str) -> Arm | None:
    """Assign identified users by the first bit of an unambiguous hash tuple."""
    if not user_id.strip():
        return None
    return "control" if _digest(user_id, experiment_id, salt)[0] < 128 else "treatment"


def planned_sample_size(baseline: float, mde: float, alpha: float, power: float) -> int:
    """Return the normal-approximation sample size per equal-allocation arm."""
    treatment = baseline + mde
    if not 0 < baseline < treatment < 1 or not 0 < alpha < 1 or not 0.5 < power < 1:
        raise ValueError("Invalid experiment planning parameters")
    pooled = (baseline + treatment) / 2
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_power = NormalDist().inv_cdf(power)
    return ceil(
        (
            z_alpha * sqrt(2 * pooled * (1 - pooled))
            + z_power * sqrt(baseline * (1 - baseline) + treatment * (1 - treatment))
        )
        ** 2
        / mde**2
    )


def _wilson(successes: int, count: int) -> tuple[float, float]:
    rate = successes / count
    denominator = 1 + _Z**2 / count
    center = (rate + _Z**2 / (2 * count)) / denominator
    radius = _Z * sqrt(rate * (1 - rate) / count + _Z**2 / (4 * count**2)) / denominator
    return max(0.0, center - radius), min(1.0, center + radius)


def conversion_difference(
    control_successes: int,
    control_count: int,
    treatment_successes: int,
    treatment_count: int,
) -> dict[str, object]:
    """Compare independent proportions with a two-sided Newcombe–Wilson interval."""
    if not (
        0 <= control_successes <= control_count
        and 0 <= treatment_successes <= treatment_count
    ):
        raise ValueError("Invalid conversion counts")
    if not control_count or not treatment_count:
        return {"difference": None, "relative_lift": None, "ci95": None}
    control, treatment = (
        control_successes / control_count,
        treatment_successes / treatment_count,
    )
    c_low, c_high = _wilson(control_successes, control_count)
    t_low, t_high = _wilson(treatment_successes, treatment_count)
    delta = treatment - control
    return {
        "difference": delta,
        "relative_lift": delta / control if control else None,
        "ci95": [
            max(-1.0, delta - sqrt((treatment - t_low) ** 2 + (c_high - control) ** 2)),
            min(1.0, delta + sqrt((t_high - treatment) ** 2 + (control - c_low) ** 2)),
        ],
    }


def allocation_check(control: int, treatment: int) -> dict[str, object]:
    expected = (control + treatment) / 2
    if expected < 5:
        return {"expected_per_arm": expected, "p_value": None, "flagged": None}
    chi_square = ((control - expected) ** 2 + (treatment - expected) ** 2) / expected
    p_value = erfc(sqrt(chi_square / 2))
    return {"expected_per_arm": expected, "p_value": p_value, "flagged": p_value < 0.01}


@dataclass(frozen=True, slots=True)
class Exposure:
    exposure_id: str
    user_id: str
    arm: Arm
    strategy_id: str
    timestamp: str
    query: str
    shown: tuple[str, ...]
    clicked_product: str | None
    purchased: bool
    abandoned: bool
    ranking_ms: float


@dataclass(frozen=True, slots=True)
class Outcome:
    user_id: str
    arm: Arm
    exposed: bool
    purchased: bool
    clicked: bool
    zero_result: bool
    abandoned: bool


def _summarize(
    arm: Arm, users: list[Outcome], exposures: list[Exposure]
) -> dict[str, object]:
    included = [user for user in users if user.arm == arm]
    count = len(included)
    latency = sorted(
        exposure.ranking_ms for exposure in exposures if exposure.arm == arm
    )
    counts = {
        field: sum(getattr(user, field) for user in included)
        for field in ("exposed", "purchased", "clicked", "zero_result", "abandoned")
    }
    return {
        "assigned": count,
        **counts,
        "search_exposures": len(latency),
        **{
            f"{field}_rate": value / count if count else None
            for field, value in counts.items()
        },
        "ranking_latency_p95_ms": latency[ceil(0.95 * len(latency)) - 1]
        if latency
        else None,
    }


def simulate_experiment(
    directory: Path,
    profile: str,
    seed: int,
    root: Path,
    *,
    experiment_id: str = "lexical-hybrid-v1",
    salt: str = "commerce-lab-public-simulation",
) -> Path:
    if not experiment_id.strip() or not salt.strip():
        raise ValueError("Experiment ID and salt must be nonempty")
    index = load_search_index(directory, profile, seed)
    version = index.dataset_version
    assert version is not None
    products = list(read_products(directory))
    intents = tuple(sorted(INTENTS))
    qrels = {query: judge(query, products) for query in intents}
    prices = {product.product_id: product.price_cents for product in products}
    stop = _START + timedelta(days=_WINDOW_DAYS)
    filters = SearchFilters(in_stock=True)
    exposures: list[Exposure] = []
    users: list[Outcome] = []
    excluded = 0
    seen: set[str] = set()
    with pq.ParquetFile(directory / "users.parquet") as parquet:
        for batch in parquet.iter_batches(columns=["user_id", "segment"]):
            for row in batch.to_pylist():
                user_id = row["user_id"]
                if not isinstance(user_id, str) or not user_id.strip():
                    excluded += 1
                    continue
                if user_id in seen:
                    raise ValueError("Experiment input contains a duplicate user ID")
                seen.add(user_id)
                arm = assign(user_id, experiment_id, salt)
                assert arm is not None
                rng = random.Random(
                    int.from_bytes(_digest(seed, user_id, "behavior-v1"))
                )
                # Common random inputs make assignment independent of activity and latent behavior.
                active = rng.random() >= 0.15
                plan = (
                    sorted(
                        [
                            (
                                rng.randrange(_WINDOW_DAYS * 24),
                                rng.choice(intents),
                                rng.random(),
                                rng.random(),
                                rng.random(),
                            )
                            for _ in range(rng.randint(1, 3))
                        ],
                    )
                    if active
                    else []
                )
                user_exposures = []
                for number, (
                    hour,
                    query,
                    abandon_draw,
                    click_draw,
                    purchase_draw,
                ) in enumerate(plan):
                    start = perf_counter_ns()
                    ranking = index.engine.rank(
                        query,
                        filters,
                        limit=_TOP,
                        strategy="lexical_v1" if arm == "control" else "hybrid_v1",
                    )
                    latency = (perf_counter_ns() - start) / 1_000_000
                    shown = tuple(hit.item_id for hit in ranking.hits)
                    abandoned = abandon_draw < (0.10 if shown else 0.70)
                    clicked = None
                    # Click propensity depends on independent intent grades and position.
                    if not abandoned:
                        for position, item_id in enumerate(shown, 1):
                            click_draw -= (
                                0.01 + 0.09 * qrels[query].get(item_id, 0)
                            ) / position
                            if click_draw < 0:
                                clicked = item_id
                                break
                    purchased = False
                    if clicked:
                        segment = {
                            "enthusiast": 1.3,
                            "regular": 1.0,
                            "occasional": 0.7,
                        }.get(row["segment"], 1.0)
                        price_factor = 0.6 + 0.4 / (1 + prices[clicked] / 10_000)
                        propensity = (
                            (0.035 + 0.06 * qrels[query].get(clicked, 0))
                            * price_factor
                            * segment
                        )
                        purchased = purchase_draw < propensity
                    timestamp = _START + timedelta(hours=hour, minutes=number)
                    user_exposures.append(
                        Exposure(
                            _digest(experiment_id, salt, user_id, number).hex()[:24],
                            user_id,
                            arm,
                            ranking.strategy_id,
                            timestamp.isoformat(),
                            query,
                            shown,
                            clicked,
                            purchased,
                            abandoned,
                            latency,
                        )
                    )
                exposures.extend(user_exposures)
                users.append(
                    Outcome(
                        user_id,
                        arm,
                        bool(user_exposures),
                        any(event.purchased for event in user_exposures),
                        any(event.clicked_product for event in user_exposures),
                        any(not event.shown for event in user_exposures),
                        any(event.abandoned for event in user_exposures),
                    )
                )
    assignments = {row.user_id: row.arm for row in users}
    exposure_counts = Counter(exposure.user_id for exposure in exposures)
    if (
        len({item.exposure_id for item in exposures}) != len(exposures)
        or any(
            assignments.get(item.user_id) != item.arm
            or _STRATEGY[item.arm] != item.strategy_id
            or not _START <= datetime.fromisoformat(item.timestamp) < stop
            or (
                item.clicked_product is not None
                and item.clicked_product not in item.shown
            )
            for item in exposures
        )
        or any(row.exposed != bool(exposure_counts[row.user_id]) for row in users)
    ):
        raise ValueError("Experiment exposure integrity failed")
    counts = Counter(row.arm for row in users)
    successes = Counter(row.arm for row in users if row.purchased)
    required = planned_sample_size(_BASELINE, _MDE, _ALPHA, _POWER)
    config: dict[str, object] = {
        "experiment_id": experiment_id,
        "salt": salt,
        "seed": seed,
        "allocation": [0.5, 0.5],
        "unit": "synthetic_user",
        "window_start": _START.isoformat(),
        "window_end_exclusive": stop.isoformat(),
        "top_k": _TOP,
        "planned_baseline": _BASELINE,
        "planned_mde": _MDE,
        "alpha": _ALPHA,
        "power": _POWER,
        "required_per_arm": required,
        "srm_alpha": 0.01,
        "simulator": "behavior-v1",
        "primary": "assigned user with a purchase",
        "strategies": _STRATEGY,
    }
    with new_run(dataset_artifacts(root, version) / "experiment") as (
        stage,
        destination,
    ):
        for name, rows in (
            (
                "assignments",
                [{"user_id": row.user_id, "arm": row.arm} for row in users],
            ),
            ("exposures", [asdict(row) for row in exposures]),
            ("outcomes", [asdict(row) for row in users]),
        ):
            with (stage / f"{name}.jsonl").open(
                "w", encoding="utf-8", newline="\n"
            ) as stream:
                for row in rows:
                    stream.write(json.dumps(row, allow_nan=False) + "\n")
        write_json(
            stage / "run.json",
            {
                "run_id": destination.name,
                "dataset_version": version,
                "source": "synthetic_experiment",
                "created_at": datetime.now(UTC).isoformat(),
                "config": config,
                "config_hash": config_hash(config),
                "excluded_anonymous": excluded,
                "exposure_integrity": "passed",
                "groups": {arm: _summarize(arm, users, exposures) for arm in _ARMS},
                "primary": conversion_difference(
                    successes["control"],
                    counts["control"],
                    successes["treatment"],
                    counts["treatment"],
                ),
                "srm": allocation_check(counts["control"], counts["treatment"]),
                "reached_planned_sample": min(counts["control"], counts["treatment"])
                >= required,
            },
        )
    return destination
