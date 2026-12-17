"""Serialized append-only demo log and durable interaction deduplication."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import BinaryIO, Literal

from filelock import FileLock


class EventConflictError(ValueError):
    """An event ID already contains a different payload."""


class EventReferenceError(ValueError):
    """An interaction does not match its product or recorded exposure."""


@dataclass(frozen=True, slots=True)
class Exposure:
    exposure_id: str
    kind: Literal["search", "recommendations"]
    session_id: str | None
    dataset_version: str
    timestamp: str
    product_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DemoEvent:
    event_id: str
    event_type: str
    timestamp: str
    session_id: str
    product_id: str | None = None
    query_id: str | None = None
    recommendation_id: str | None = None
    order_id: str | None = None
    amount_cents: int | None = None


class EventStore:
    """Own one JSONL writer and index committed exposures and event IDs."""

    @classmethod
    @contextmanager
    def open(cls, path: Path) -> Iterator["EventStore"]:
        path.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(str(path) + ".lock", timeout=0), path.open("a+b") as stream:
            yield cls(stream)

    def __init__(self, stream: BinaryIO) -> None:
        self._stream = stream
        self._mutex = Lock()
        self._write_failed = False
        self._events: dict[str, dict[str, object]] = {}
        self._exposures: dict[str, Exposure] = {}
        stream.seek(0)
        for line in stream:
            if not line.endswith(b"\n"):
                raise ValueError("Incomplete demo log line")
            record = json.loads(line)
            try:
                if record["kind"] == "event":
                    event = record["event"]
                    event_id = event["event_id"]
                    if event_id in self._events:
                        raise ValueError("Duplicate event ID in demo log")
                    self._events[event_id] = event
                elif record["kind"] == "exposure":
                    exposure = record["exposure"]
                    exposure["product_ids"] = tuple(exposure["product_ids"])
                    entry = Exposure(**exposure)
                    if entry.exposure_id in self._exposures:
                        raise ValueError("Duplicate exposure ID in demo log")
                    self._exposures[entry.exposure_id] = entry
                elif record["kind"] != "rejection":
                    raise ValueError("Unknown record kind in demo log")
            except (KeyError, TypeError) as error:
                raise ValueError("Invalid demo log record") from error

    def _append(self, kind: str, **payload: object) -> None:
        if self._write_failed:
            raise OSError("Demo log writer unavailable")
        line = (
            json.dumps(
                {"kind": kind, "source": "demo", **payload},
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        try:
            if self._stream.write(line) != len(line):
                raise OSError("Incomplete demo log write")
            self._stream.flush()
            os.fsync(self._stream.fileno())
        except OSError:
            self._write_failed = True
            raise

    def record_exposure(self, exposure: Exposure, details: dict[str, object]) -> None:
        with self._mutex:
            self._append("exposure", exposure=asdict(exposure), details=details)
            self._exposures[exposure.exposure_id] = exposure

    def reject(self, reason: str) -> None:
        with self._mutex:
            self._reject(reason)

    def _reject(self, reason: str) -> None:
        self._append(
            "rejection", reason=reason, timestamp=datetime.now(UTC).isoformat()
        )

    def record_event(
        self, event: DemoEvent, *, known_product: bool, dataset_version: str
    ) -> bool:
        """Return True for a new record or False for an identical retry."""
        payload = asdict(event)
        with self._mutex:
            previous = self._events.get(event.event_id)
            if previous is not None:
                if previous == payload:
                    return False
                self._reject("event_id_conflict")
                raise EventConflictError(
                    "Event ID already contains a different payload"
                )
            try:
                self._validate_reference(event, known_product, dataset_version)
            except EventReferenceError:
                self._reject("invalid_reference")
                raise
            self._append("event", event=payload, dataset_version=dataset_version)
            self._events[event.event_id] = payload
        return True

    def _validate_reference(
        self, event: DemoEvent, known_product: bool, dataset_version: str
    ) -> None:
        if event.product_id is not None and not known_product:
            raise EventReferenceError("Unknown product ID")
        exposure_id = event.recommendation_id or event.query_id
        if exposure_id is None:
            return
        exposure = self._exposures.get(exposure_id)
        kind = "recommendations" if event.recommendation_id else "search"
        if (
            exposure is None
            or exposure.kind != kind
            or exposure.dataset_version != dataset_version
        ):
            raise EventReferenceError("Unknown exposure for this dataset")
        if exposure.session_id is not None and exposure.session_id != event.session_id:
            raise EventReferenceError("Session does not match the recorded exposure")
        if (
            event.product_id is not None
            and event.product_id not in exposure.product_ids
        ):
            raise EventReferenceError("Product was not in the recorded exposure")
        if datetime.fromisoformat(event.timestamp) < datetime.fromisoformat(
            exposure.timestamp
        ):
            raise EventReferenceError(
                "Interaction timestamp precedes the recorded exposure"
            )
