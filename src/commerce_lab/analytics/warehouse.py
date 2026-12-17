"""Build a local DuckDB warehouse and atomically publish completed refreshes."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import duckdb
import pyarrow as pa
from filelock import FileLock

from commerce_lab.analytics.load_events import load_demo
from commerce_lab.data.manifest import validate_snapshot
from commerce_lab.data.parquet import SCHEMAS, UTC_TIME
from commerce_lab.evaluation.artifacts import dataset_artifacts

_TEXT, _INT, _REAL = pa.string(), pa.int64(), pa.float64()
_EVENTS = pa.schema([*SCHEMAS["events"], ("recommendation_id", _TEXT)])
_RECOMMENDATIONS = pa.schema(
    [
        ("recommendation_id", _TEXT),
        ("strategy", _TEXT),
        ("product_id", _TEXT),
        ("rank", _INT),
        ("score", _REAL),
        ("shown_at", UTC_TIME),
    ]
)
_REJECTIONS = pa.schema([("log_file", _TEXT), ("line_number", _INT), ("reason", _TEXT)])
_EVALUATIONS = pa.schema(
    [
        ("run_id", _TEXT),
        ("dataset_version", _TEXT),
        ("split", _TEXT),
        ("seed", _INT),
        ("created_at", UTC_TIME),
        ("config_hash", _TEXT),
        ("task", _TEXT),
        ("strategy", _TEXT),
        ("k", _INT),
        ("cases", _INT),
        ("metrics_json", _TEXT),
    ]
)
_BENCHMARKS = pa.schema(
    [
        ("run_id", _TEXT),
        ("dataset_version", _TEXT),
        ("seed", _INT),
        ("created_at", UTC_TIME),
        ("operation", _TEXT),
        ("strategy", _TEXT),
        ("phase", _TEXT),
        ("size", _INT),
        ("repeats", _INT),
        ("samples", _INT),
        ("p50_ms", _REAL),
        ("p95_ms", _REAL),
        ("p99_ms", _REAL),
        ("peak_memory_bytes", _INT),
        ("build_ms", _REAL),
        ("hardware_json", _TEXT),
        ("config_json", _TEXT),
        ("case_metrics_json", _TEXT),
    ]
)


def _artifact_rows(directory: Path, kind: str, version: str) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for path in sorted((directory / kind).glob("*/run.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["dataset_version"] != version or report["run_id"] != path.parent.name:
            raise ValueError(f"Run provenance does not match its path: {path.name}")
        for metric in report["metrics"]:
            row = {
                **metric,
                "run_id": report["run_id"],
                "dataset_version": version,
                "seed": report["seed"],
                "created_at": datetime.fromisoformat(report["created_at"]),
            }
            if kind == "evaluation":
                row.update(
                    split=report["split"],
                    config_hash=report["config_hash"],
                    metrics_json=json.dumps(metric),
                )
            else:
                row.update(
                    hardware_json=json.dumps(report["hardware"]),
                    config_json=json.dumps(report["config"]),
                    case_metrics_json=json.dumps(metric["cases"]),
                )
            rows.append(row)
    return rows


def _stage(
    connection: duckdb.DuckDBPyConnection,
    directory: Path,
    version: str,
    artifact_directory: Path,
    logs: Sequence[Path],
) -> None:
    for table in ("products", "sessions", "queries", "impressions", "events"):
        connection.execute(
            f"CREATE TEMP TABLE synthetic_{table} AS SELECT * FROM read_parquet(?)",
            [str(directory / f"{table}.parquet")],
        )
    products = frozenset(
        row[0]
        for row in connection.execute(
            "SELECT product_id FROM synthetic_products"
        ).fetchall()
    )
    batch = load_demo(logs, version, products)
    for name, rows, schema in (
        ("demo_queries", batch.queries, SCHEMAS["queries"]),
        ("demo_impressions", batch.impressions, SCHEMAS["impressions"]),
        ("demo_events", batch.events, _EVENTS),
        ("demo_recommendations", batch.recommendation_impressions, _RECOMMENDATIONS),
        ("demo_rejections", batch.rejections, _REJECTIONS),
        (
            "offline_input",
            _artifact_rows(artifact_directory, "evaluation", version),
            _EVALUATIONS,
        ),
        (
            "benchmark_input",
            _artifact_rows(artifact_directory, "benchmark", version),
            _BENCHMARKS,
        ),
    ):
        connection.register(name, pa.Table.from_pylist(rows, schema=schema))
    connection.execute(
        "CREATE TABLE refresh_info AS SELECT ? AS dataset_version, ?::TIMESTAMPTZ AS loaded_at",
        [version, datetime.now(UTC)],
    )
    for name, sql in {
        "stg_products": "SELECT * FROM synthetic_products",
        "stg_queries": """SELECT 'synthetic' AS source, * FROM synthetic_queries
                         UNION ALL BY NAME SELECT 'demo' AS source, * FROM demo_queries""",
        "stg_impressions": """SELECT 'synthetic' AS source, * FROM synthetic_impressions
                             UNION ALL BY NAME SELECT 'demo' AS source, * FROM demo_impressions""",
        "stg_recommendation_impressions": "SELECT 'demo' AS source, * FROM demo_recommendations",
        "stg_events": """SELECT * FROM synthetic_events
                       UNION ALL BY NAME SELECT * REPLACE ('demo' AS source) FROM demo_events""",
        "stg_sessions": """SELECT 'synthetic' AS source, * FROM synthetic_sessions
            UNION ALL BY NAME
            SELECT 'demo' AS source, session_id, min(time) AS started_at, max(time) AS ended_at
            FROM (SELECT session_id, requested_at AS time FROM demo_queries
                  UNION ALL SELECT session_id, timestamp AS time FROM demo_events)
            WHERE session_id IS NOT NULL GROUP BY session_id""",
    }.items():
        connection.execute(
            f"CREATE TABLE {name} AS SELECT *, ? AS dataset_version FROM ({sql})",
            [version],
        )
    for name, source in (
        ("load_rejections", "demo_rejections"),
        ("evaluation_runs", "offline_input"),
        ("benchmark_runs", "benchmark_input"),
    ):
        connection.execute(f"CREATE TABLE {name} AS SELECT * FROM {source}")


def _validate_grains(connection: duckdb.DuckDBPyConnection) -> None:
    checks = (
        (
            "products",
            "SELECT product_id FROM stg_products GROUP BY 1 HAVING count(*) > 1 OR product_id IS NULL",
        ),
        (
            "queries",
            "SELECT source, query_id FROM stg_queries GROUP BY 1, 2 HAVING count(*) > 1 OR query_id IS NULL",
        ),
        (
            "sessions",
            "SELECT source, session_id FROM stg_sessions GROUP BY 1, 2 HAVING count(*) > 1 OR session_id IS NULL",
        ),
        (
            "events",
            "SELECT source, event_id FROM stg_events GROUP BY 1, 2 HAVING count(*) > 1 OR event_id IS NULL",
        ),
        (
            "impression rank",
            "SELECT source, query_id, rank FROM stg_impressions GROUP BY 1, 2, 3 HAVING count(*) > 1 OR rank IS NULL OR rank < 1",
        ),
        (
            "impression product",
            "SELECT source, query_id, product_id FROM stg_impressions GROUP BY 1, 2, 3 HAVING count(*) > 1 OR product_id IS NULL",
        ),
        (
            "impression references",
            """SELECT i.query_id FROM stg_impressions i
         LEFT JOIN stg_queries q USING (source, query_id) LEFT JOIN stg_products p USING (product_id)
         WHERE q.query_id IS NULL OR p.product_id IS NULL""",
        ),
        (
            "query session",
            """SELECT q.query_id FROM stg_queries q LEFT JOIN stg_sessions s USING (source, session_id)
         WHERE q.session_id IS NOT NULL AND s.session_id IS NULL""",
        ),
        (
            "event references",
            """SELECT e.event_id FROM stg_events e
         LEFT JOIN stg_queries q USING (source, query_id) LEFT JOIN stg_products p USING (product_id)
         LEFT JOIN stg_sessions s ON s.source = e.source AND s.session_id = e.session_id
         WHERE (e.query_id IS NOT NULL AND q.query_id IS NULL) OR (e.product_id IS NOT NULL AND p.product_id IS NULL)
         OR s.session_id IS NULL OR e.timestamp IS NULL""",
        ),
        (
            "event types",
            """SELECT event_id FROM stg_events WHERE event_type IS NULL OR event_type NOT IN
         ('search', 'impression', 'click', 'add_to_cart', 'purchase', 'recommendation_impression', 'recommendation_click')
         OR (event_type = 'purchase' AND (order_id IS NULL OR amount_cents IS NULL OR amount_cents < 0))
         OR (event_type <> 'purchase' AND amount_cents IS NOT NULL)""",
        ),
        (
            "click exposure references",
            """SELECT e.event_id FROM stg_events e
            LEFT JOIN stg_impressions i USING (source, query_id, product_id)
            WHERE e.event_type = 'click' AND (i.product_id IS NULL OR e.timestamp < i.shown_at)""",
        ),
        (
            "recommendation click exposure references",
            """SELECT e.event_id FROM stg_events e
            LEFT JOIN stg_recommendation_impressions i USING (source, recommendation_id, product_id)
            WHERE e.event_type = 'recommendation_click' AND (i.product_id IS NULL OR e.timestamp < i.shown_at)""",
        ),
        (
            "exposure reconciliation",
            "SELECT query_id FROM fct_search_query WHERE result_count IS NULL OR result_count <> impressions",
        ),
        (
            "evaluation grain",
            """SELECT run_id FROM evaluation_runs
         GROUP BY run_id, task, strategy, split, k HAVING count(*) > 1""",
        ),
        (
            "benchmark grain",
            """SELECT run_id FROM benchmark_runs
         GROUP BY run_id, operation, size, strategy, phase HAVING count(*) > 1""",
        ),
    )
    for name, sql in checks:
        if connection.execute(f"SELECT 1 FROM ({sql}) LIMIT 1").fetchone() is not None:
            raise ValueError(f"Warehouse invariant failed: {name}")


def refresh_analytics(
    directory: Path, profile: str, seed: int, root: Path, logs: Sequence[Path]
) -> Path:
    version = str(validate_snapshot(directory, profile, seed)["dataset_version"])
    base = dataset_artifacts(root, version)
    base.mkdir(parents=True, exist_ok=True)
    output = base / "analytics.duckdb"
    with (
        FileLock(str(output) + ".refresh.lock", timeout=0),
        TemporaryDirectory(dir=base) as stage,
    ):
        database = Path(stage) / output.name
        with duckdb.connect(str(database)) as connection:
            connection.execute("SET TimeZone = 'UTC'")
            _stage(connection, directory, version, base, logs)
            connection.execute(
                Path(__file__)
                .with_name("sql")
                .joinpath("marts.sql")
                .read_text(encoding="utf-8")
            )
            _validate_grains(connection)
        database.replace(output)
    return output


def read_rows(
    database: Path, sql: str, params: Sequence[object] = ()
) -> list[dict[str, Any]]:
    with duckdb.connect(str(database), read_only=True) as connection:
        connection.execute("SET TimeZone = 'UTC'")
        cursor = connection.execute(sql, list(params))
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
