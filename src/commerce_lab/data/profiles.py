"""Profile sizes and UTC observation window for synthetic snapshots."""

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True)
class Profile:
    products: int
    users: int
    events: int


PROFILES = {
    "tiny": Profile(100, 30, 1_000),
    "demo": Profile(10_000, 5_000, 150_000),
    "stress": Profile(100_000, 20_000, 1_000_000),
}
WINDOW_START = datetime(2025, 1, 1, tzinfo=UTC)
WINDOW_END = datetime(2025, 2, 1, tzinfo=UTC)
VALIDATION_START = WINDOW_START + (WINDOW_END - WINDOW_START) * 0.6
TEST_START = WINDOW_START + (WINDOW_END - WINDOW_START) * 0.8
