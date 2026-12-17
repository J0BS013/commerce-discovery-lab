"""Local immutable run directories scoped to a verified dataset version."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

DEFAULT_ARTIFACT_ROOT = Path("artifacts")


def dataset_artifacts(root: Path, dataset_version: str) -> Path:
    if len(dataset_version) != 64 or any(
        char not in "0123456789abcdef" for char in dataset_version
    ):
        raise ValueError("Invalid dataset version")
    return root / "runs" / dataset_version


def config_hash(configuration: dict[str, object]) -> str:
    return sha256(json.dumps(configuration, sort_keys=True).encode()).hexdigest()


def write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


@contextmanager
def new_run(parent: Path) -> Iterator[tuple[Path, Path]]:
    """Make the complete run visible with a same-filesystem rename."""
    parent.mkdir(parents=True, exist_ok=True)
    destination = parent / uuid4().hex
    with TemporaryDirectory(dir=parent, prefix=".building-") as temporary:
        stage = Path(temporary) / "run"
        stage.mkdir()
        yield stage, destination
        stage.rename(destination)
