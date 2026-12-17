import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from commerce_lab.analytics.warehouse import read_rows, refresh_analytics
from commerce_lab.api.app import create_app
from commerce_lab.api.dependencies import Settings
from commerce_lab.cli import main
from commerce_lab.data.generator import generate_snapshot
from commerce_lab.data.manifest import validate_snapshot
from commerce_lab.evaluation.artifacts import dataset_artifacts


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_snapshot("tiny", 42, tmp_path_factory.mktemp("m5-snapshot"))


def _report(directory: Path, kind: str) -> dict[str, Any]:
    [path] = list((directory / kind).glob("*/run.json"))
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_tiny_cli_produces_evaluation_benchmark_and_marts(
    snapshot: Path, tmp_path: Path
) -> None:
    version = str(validate_snapshot(snapshot, "tiny", 42)["dataset_version"])
    base = dataset_artifacts(tmp_path, version)
    options = [
        "--profile",
        "tiny",
        "--data-root",
        str(snapshot.parents[1]),
        "--artifact-root",
        str(tmp_path),
    ]
    assert main(["evaluate", *options, "--split", "test"]) == 0
    assert main(["benchmark", *options, "--probes", "7", "--repeats", "1"]) == 0
    assert main(["analytics-refresh", *options]) == 0
    report = _report(base, "evaluation")
    assert report["split"] == "test"
    assert report["config"]["fit_cutoff_exclusive"] < report["config"]["holdout_start"]
    assert {row["task"] for row in report["metrics"]} == {"search", "recommendations"}
    for row in report["metrics"]:
        for metric in (
            "precision",
            "recall",
            "ndcg",
            "mrr",
            "hit_rate",
            "catalog_coverage",
            "category_diversity",
        ):
            if row.get(metric) is not None:
                assert 0 <= row[metric] <= 1
    assert any(
        row["no_relevant"] > 0 and row["zero_results"] > 0
        for row in report["metrics"]
        if row["task"] == "search"
    )
    [qrels_path] = list((base / "evaluation").glob("*/qrels.parquet"))
    judgments = pq.read_table(qrels_path).to_pylist()
    assert judgments and {row["split"] for row in judgments} == {"test"}
    assert len(judgments) == len(
        {(row["eval_query_id"], row["product_id"]) for row in judgments}
    )
    timings = _report(base, "benchmark")["metrics"]
    assert len(timings) == 16
    assert all(
        row["equivalent"]
        and row["samples"] == 7
        and row["p99_ms"] >= row["p50_ms"] >= 0
        for row in timings
    )
    database = base / "analytics.duckdb"
    [counts] = read_rows(
        database,
        """
        SELECT (SELECT count(*) FROM mart_offline_quality) AS evaluation_rows,
               (SELECT count(*) FROM mart_benchmark) AS benchmark_rows,
               (SELECT count(*) FROM fct_search_query) AS queries,
               (SELECT count(*) FROM fct_search_impression) AS impressions,
               (SELECT sum(queries) FROM mart_search_daily) AS mart_queries,
               (SELECT sum(impressions) FROM mart_search_daily) AS mart_impressions
    """,
    )
    assert counts["evaluation_rows"] == len(report["metrics"])
    assert counts["benchmark_rows"] == 16
    assert counts["queries"] == counts["mart_queries"]
    assert counts["impressions"] == counts["mart_impressions"]
    for function, heading in (
        ("ranking_page", "Ranking Evaluation"),
        ("benchmark_page", "Performance Benchmarks"),
        ("product_analytics_page", "Product Analytics"),
    ):
        args = f"Path({str(tmp_path)!r}), 'tiny'"
        if function != "benchmark_page":
            args = f"Path({str(tmp_path)!r}), {version!r}, 'tiny'"
        page = AppTest.from_string(
            f"from pathlib import Path\nfrom commerce_lab.analytics.views import {function}\n"
            f"{function}({args})\n",
            default_timeout=20,
        ).run()
        assert not page.exception
        assert page.header[0].value == heading
        assert page.dataframe


def test_refresh_reconciles_demo_counts_and_value_without_mixing_sources(
    snapshot: Path,
    tmp_path: Path,
) -> None:
    path = tmp_path / "demo.jsonl"
    settings = Settings(data_root=snapshot.parents[1], event_log=path)
    with TestClient(create_app(settings)) as client:
        search = client.get("/v1/search?q=wireless&limit=2&session_id=s_shared").json()
        client.get(
            "/v1/search?q=wireless&strategy=hybrid_v1&limit=2&session_id=s_shared"
        )
        client.get("/v1/search?q=space+telescope&session_id=s_exclusive")
        zone = timezone(timedelta(hours=-3))
        now = datetime.now(UTC).astimezone(zone)
        common = {
            "session_id": "s_shared",
            "query_id": search["query_id"],
            "product_id": search["results"][0]["product_id"],
            "timestamp": now.isoformat(),
        }
        for event_id, kind, extra in (
            ("click1", "click", {}),
            ("click2", "click", {}),
            ("audit", "impression", {}),
            ("cart", "add_to_cart", {}),
            ("purchase1", "purchase", {"order_id": "o_shared", "amount_cents": 1299}),
            ("purchase2", "purchase", {"order_id": "o_shared", "amount_cents": 1299}),
            (
                "unattributed",
                "purchase",
                {"query_id": None, "order_id": "o_other", "amount_cents": 500},
            ),
        ):
            response = client.post(
                "/v1/events",
                json={
                    **common,
                    "event_id": event_id,
                    "event_type": kind,
                    **extra,
                },
            )
            assert response.status_code == 201
        related = client.get(
            "/v1/products/p_0000019/recommendations?session_id=s_shared&limit=2"
        ).json()
        response = client.post(
            "/v1/events",
            json={
                "event_id": "recommendation-click",
                "session_id": "s_shared",
                "recommendation_id": related["recommendation_id"],
                "product_id": related["results"][0]["product_id"],
                "timestamp": datetime.now(UTC).astimezone(zone).isoformat(),
                "event_type": "recommendation_click",
            },
        )
        assert response.status_code == 201
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    first_click = next(
        record for record in rows if record.get("event", {}).get("event_id") == "click1"
    )
    with path.open("a", encoding="utf-8") as log:
        log.write(json.dumps(first_click) + "\n")
        conflict = {
            **first_click,
            "event": {**first_click["event"], "product_id": "changed"},
        }
        log.write(json.dumps(conflict) + "\n")
        log.write("partial")
    database = refresh_analytics(snapshot, "tiny", 42, tmp_path, [path])
    [lexical] = read_rows(
        database,
        "SELECT * FROM mart_search_daily WHERE source='demo' AND strategy='lexical_v1'",
    )
    assert lexical["queries"] == 2 and lexical["zero_results"] == 1
    assert (
        lexical["query_ctr"]
        == lexical["impression_ctr"]
        == lexical["conversion_rate"]
        == 0.5
    )
    assert lexical["revenue_cents"] == 1299 and lexical[
        "revenue_per_search_usd"
    ] == pytest.approx(6.495)
    [session] = read_rows(
        database,
        "SELECT * FROM mart_search_funnel WHERE source='demo' AND strategy='lexical_v1'",
    )
    assert session["sessions"] == 1 and session["engaged_sessions"] == 0
    [overall] = read_rows(
        database,
        "SELECT sum(revenue_cents) AS revenue, sum(unattributed_revenue_cents) AS other FROM mart_product_daily WHERE source='demo'",
    )
    assert overall == {"revenue": 1799, "other": 500}
    [recommendation] = read_rows(
        database,
        "SELECT recommendation_ctr FROM mart_recommendation_daily WHERE source='demo'",
    )
    assert recommendation["recommendation_ctr"] == 0.5
    [synthetic] = read_rows(
        database,
        "SELECT sum(measured_queries) AS measured, max(p95_ms) AS latency FROM mart_search_daily WHERE source='synthetic'",
    )
    assert synthetic == {"measured": 0, "latency": None}
    assert {
        row["reason"]
        for row in read_rows(database, "SELECT reason FROM load_rejections")
    } == {
        "event_id_conflict",
        "incomplete_line",
    }
    [record] = read_rows(
        database,
        "SELECT timestamp FROM fct_interaction WHERE source='demo' AND event_id='click1'",
    )
    assert record["timestamp"].utcoffset() == timedelta(0)
    refresh_analytics(snapshot, "tiny", 42, tmp_path, [path])
    assert read_rows(
        database, "SELECT count(*) AS events FROM fct_interaction WHERE source='demo'"
    ) == [{"events": 8}]
