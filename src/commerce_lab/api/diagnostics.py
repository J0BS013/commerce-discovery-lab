"""Opt-in, bounded request measurements with fixed-cardinality labels."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from math import ceil
from threading import Lock

_METHODS = frozenset({"GET", "POST", "HEAD", "OPTIONS", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True, slots=True)
class RequestMeasurement:
    method: str
    route: str
    status_family: str
    total: int
    latency_samples: int
    p50_ms: float
    p95_ms: float


class RequestDiagnostics:
    """Keep cumulative counts and only the latest N timings for each route label."""

    def __init__(self, sample_limit: int = 256) -> None:
        if sample_limit < 1:
            raise ValueError("Diagnostics sample limit must be positive")
        self._totals: Counter[tuple[str, str, str]] = Counter()
        self._timings: dict[tuple[str, str, str], deque[float]] = defaultdict(
            lambda: deque(maxlen=sample_limit)
        )
        self._lock = Lock()

    def record(self, method: str, route: str, status: int, elapsed_ms: float) -> None:
        key = (method if method in _METHODS else "OTHER", route, f"{status // 100}xx")
        with self._lock:
            self._totals[key] += 1
            self._timings[key].append(elapsed_ms)

    def snapshot(self) -> tuple[RequestMeasurement, ...]:
        with self._lock:
            series = [
                (key, total, tuple(self._timings[key]))
                for key, total in sorted(self._totals.items())
            ]
        return tuple(_summary(key, total, values) for key, total, values in series)


def _summary(
    key: tuple[str, str, str], total: int, values: tuple[float, ...]
) -> RequestMeasurement:
    ordered = sorted(values)
    count = len(ordered)
    return RequestMeasurement(
        *key,
        total,
        count,
        ordered[ceil(0.50 * count) - 1],
        ordered[ceil(0.95 * count) - 1],
    )
