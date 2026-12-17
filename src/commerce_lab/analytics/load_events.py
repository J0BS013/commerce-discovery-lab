"""Batch validation of M4 JSONL without modifying the API writer's log."""

import json
import os
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat, ValidationError

from commerce_lab.api.schemas import EventInput, Identifier


class LoggedExposure(BaseModel):
    exposure_id: Identifier
    kind: Literal["search", "recommendations"]
    session_id: Identifier | None
    dataset_version: str
    timestamp: AwareDatetime
    product_ids: list[Identifier]


class LoggedImpression(BaseModel):
    product_id: Identifier
    rank: int = Field(ge=1, strict=True)
    score: FiniteFloat


class LoggedDetails(BaseModel):
    strategy: Literal[
        "lexical_v1",
        "popularity_v1",
        "hybrid_v1",
        "cooccurrence_v1",
        "category_popularity_v1",
    ]
    impressions: list[LoggedImpression]
    result_count: int | None = Field(default=None, ge=0, strict=True)
    latency_ms: Annotated[FiniteFloat, Field(ge=0)] | None = None
    index_version: str | None = None
    anchor_product_id: Identifier | None = None


@dataclass(slots=True)
class DemoBatch:
    queries: list[dict[str, object]] = field(default_factory=list)
    impressions: list[dict[str, object]] = field(default_factory=list)
    recommendation_impressions: list[dict[str, object]] = field(default_factory=list)
    events: list[dict[str, object]] = field(default_factory=list)
    rejections: list[dict[str, object]] = field(default_factory=list)


def _records(
    paths: Sequence[Path], batch: DemoBatch
) -> Iterator[tuple[str, int, dict[str, Any]]]:
    for path in paths:
        if not path.exists():
            continue
        with path.open("rb") as stream:
            end = os.fstat(stream.fileno()).st_size
            number = 0
            while stream.tell() < end:
                line = stream.readline(end - stream.tell())
                number += 1
                try:
                    if not line.endswith(b"\n"):
                        raise ValueError("incomplete_line")
                    record = json.loads(line)
                    if not isinstance(record, dict) or record.get("source") != "demo":
                        raise ValueError("invalid_record")
                except ValueError:
                    reason = (
                        "incomplete_line"
                        if not line.endswith(b"\n")
                        else "invalid_json_or_source"
                    )
                    batch.rejections.append(
                        {"log_file": str(path), "line_number": number, "reason": reason}
                    )
                else:
                    yield str(path), number, record


def load_demo(
    paths: Sequence[Path], version: str, products: frozenset[str]
) -> DemoBatch:
    batch = DemoBatch()
    exposures: dict[str, tuple[LoggedExposure, LoggedDetails]] = {}
    submitted: list[tuple[str, int, EventInput]] = []
    for path, line, record in _records(paths, batch):
        location = {"log_file": path, "line_number": line}
        try:
            match record.get("kind"):
                case "rejection":
                    reason = record.get("reason")
                    safe = (
                        reason
                        if reason
                        in ("invalid_payload", "invalid_reference", "event_id_conflict")
                        else "api_rejection"
                    )
                    batch.rejections.append({**location, "reason": safe})
                case "event":
                    event_version = record.get("dataset_version")
                    if not isinstance(event_version, str):
                        batch.rejections.append(
                            {**location, "reason": "missing_dataset_version"}
                        )
                    elif event_version == version:
                        submitted.append(
                            (path, line, EventInput.model_validate(record["event"]))
                        )
                case "exposure":
                    exposure = LoggedExposure.model_validate(record["exposure"])
                    if exposure.dataset_version != version:
                        continue
                    details = LoggedDetails.model_validate(record["details"])
                    ids = [item.product_id for item in details.impressions]
                    if (
                        ids != exposure.product_ids
                        or len(ids) != len(set(ids))
                        or not set(ids) <= products
                        or [item.rank for item in details.impressions]
                        != list(range(1, len(ids) + 1))
                        or not _valid_details(exposure, details)
                        or (
                            exposure.kind == "recommendations"
                            and (
                                details.anchor_product_id not in products
                                or details.anchor_product_id in ids
                            )
                        )
                    ):
                        batch.rejections.append(
                            {**location, "reason": "invalid_exposure"}
                        )
                        continue
                    entry = (exposure, details)
                    previous = exposures.get(exposure.exposure_id)
                    if previous is not None and previous != entry:
                        batch.rejections.append(
                            {**location, "reason": "exposure_id_conflict"}
                        )
                    else:
                        exposures[exposure.exposure_id] = entry
                case _:
                    batch.rejections.append(
                        {**location, "reason": "unknown_record_kind"}
                    )
        except (ValidationError, KeyError):
            batch.rejections.append({**location, "reason": "invalid_payload"})
    for exposure, details in exposures.values():
        timestamp: datetime = exposure.timestamp
        if exposure.kind == "search":
            batch.queries.append(
                {
                    "query_id": exposure.exposure_id,
                    "session_id": exposure.session_id,
                    "requested_at": timestamp,
                    "strategy": details.strategy,
                    "index_version": details.index_version,
                    "result_count": details.result_count,
                    "latency_ms": details.latency_ms,
                }
            )
        for item in details.impressions:
            row = {
                "product_id": item.product_id,
                "rank": item.rank,
                "score": item.score,
                "shown_at": timestamp,
            }
            if exposure.kind == "search":
                batch.impressions.append({**row, "query_id": exposure.exposure_id})
            else:
                batch.recommendation_impressions.append(
                    {
                        **row,
                        "recommendation_id": exposure.exposure_id,
                        "strategy": details.strategy,
                    }
                )
    seen: dict[str, EventInput] = {}
    for path, line, event in submitted:
        previous_event = seen.get(event.event_id)
        reason = None
        if previous_event is not None:
            if previous_event == event:
                continue
            reason = "event_id_conflict"
        elif not _valid_event(event, exposures, products):
            reason = "invalid_reference"
        if reason is not None:
            batch.rejections.append(
                {"log_file": path, "line_number": line, "reason": reason}
            )
            continue
        seen[event.event_id] = event
        batch.events.append(event.model_dump())
    return batch


def _valid_details(exposure: LoggedExposure, details: LoggedDetails) -> bool:
    if exposure.kind == "search":
        return (
            details.strategy in ("lexical_v1", "popularity_v1", "hybrid_v1")
            and details.result_count == len(details.impressions)
            and details.latency_ms is not None
            and bool(details.index_version)
        )
    return details.strategy in ("cooccurrence_v1", "category_popularity_v1")


def _valid_event(
    event: EventInput,
    exposures: dict[str, tuple[LoggedExposure, LoggedDetails]],
    products: frozenset[str],
) -> bool:
    if event.product_id is not None and event.product_id not in products:
        return False
    key = event.recommendation_id or event.query_id
    if key is None:
        return True
    match = exposures.get(key)
    if match is None:
        return False
    exposure, _ = match
    kind = "recommendations" if event.recommendation_id else "search"
    return (
        exposure.kind == kind
        and (exposure.session_id is None or event.session_id == exposure.session_id)
        and event.timestamp >= exposure.timestamp
        and (event.product_id is None or event.product_id in exposure.product_ids)
    )
