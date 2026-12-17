"""Stable snapshot paths, checksums, counts, and temporal boundaries."""

import json
from hashlib import file_digest, sha256
from pathlib import Path

import pyarrow.parquet as pq

from commerce_lab.data.parquet import SCHEMAS
from commerce_lab.data.profiles import (
    PROFILES,
    TEST_START,
    VALIDATION_START,
    WINDOW_END,
    WINDOW_START,
)

SCHEMA_VERSION = 1
GENERATOR_VERSION = 2
DEFAULT_DATA_ROOT = Path("data")


def snapshot_path(
    root: Path, profile: str, seed: int, *, generator_version: int = GENERATOR_VERSION
) -> Path:
    if profile not in PROFILES:
        raise ValueError(f"Unknown dataset profile: {profile}")
    return root / profile / f"seed-{seed}-s{SCHEMA_VERSION}-g{generator_version}"


def resolve_snapshot_path(root: Path, profile: str, seed: int) -> Path:
    """Prefer the current snapshot, with compatibility for generator-v1 data."""
    current = snapshot_path(root, profile, seed)
    if current.is_dir():
        return current
    previous = snapshot_path(root, profile, seed, generator_version=1)
    if previous.is_dir():
        return previous
    raise FileNotFoundError(
        f"Snapshot missing at {current}. Run generate with the same options."
    )


def file_hash(path: Path) -> str:
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def manifest_for(
    directory: Path,
    profile: str,
    seed: int,
    *,
    generator_version: int = GENERATOR_VERSION,
) -> dict[str, object]:
    """Describe the actual files and derive the version from canonical metadata."""
    files = {}
    for table, schema in SCHEMAS.items():
        path = directory / f"{table}.parquet"
        with pq.ParquetFile(path) as parquet:
            if parquet.schema_arrow != schema:
                raise ValueError(f"Unexpected schema for {path.name}")
            files[path.name] = {
                "rows": parquet.metadata.num_rows,
                "sha256": file_hash(path),
            }
    metadata: dict[str, object] = {
        "source": "synthetic",
        "profile": profile,
        "seed": seed,
        "schema_version": SCHEMA_VERSION,
        "generator_version": generator_version,
        "window_start": WINDOW_START.isoformat(),
        "validation_start": VALIDATION_START.isoformat(),
        "test_start": TEST_START.isoformat(),
        "window_end_exclusive": WINDOW_END.isoformat(),
        "files": files,
    }
    encoded = json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return {**metadata, "dataset_version": sha256(encoded).hexdigest()}


def validate_snapshot(directory: Path, profile: str, seed: int) -> dict[str, object]:
    """Reject snapshots whose tracked contents differ from their manifest."""
    stored = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    version = stored.get("generator_version") if isinstance(stored, dict) else None
    if type(version) is not int or not 1 <= version <= GENERATOR_VERSION:
        raise ValueError(f"Unsupported generator version in {directory}")
    actual = manifest_for(directory, profile, seed, generator_version=version)
    if stored != actual:
        raise ValueError(f"Snapshot manifest does not match files in {directory}")
    return actual
