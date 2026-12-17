import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from commerce_lab.analytics.warehouse import read_rows, refresh_analytics
from commerce_lab.api.app import create_app
from commerce_lab.api.dependencies import Settings
from commerce_lab.api.diagnostics import RequestDiagnostics
from commerce_lab.cli import main
from commerce_lab.data.generator import generate_snapshot
from commerce_lab.data.manifest import validate_snapshot
from commerce_lab.evaluation.artifacts import dataset_artifacts


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_snapshot("tiny", 42, tmp_path_factory.mktemp("m6-tiny"))


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_real_snapshot_experiment_and_search_extension_reports(
    snapshot: Path, tmp_path: Path
) -> None:
    options = [
        "--profile",
        "tiny",
        "--data-root",
        str(snapshot.parents[1]),
        "--artifact-root",
        str(tmp_path),
    ]
    assert main(["experiment", *options]) == 0
    assert main(["evaluate-extensions", *options, "--per-template", "3"]) == 0
    base = dataset_artifacts(
        tmp_path, str(validate_snapshot(snapshot, "tiny", 42)["dataset_version"])
    )
    [experiment] = list((base / "experiment").glob("*/run.json"))
    report = json.loads(experiment.read_text())
    assert report["source"] == "synthetic_experiment"
    assignments = {
        row["user_id"]: row["arm"]
        for row in _jsonl(experiment.with_name("assignments.jsonl"))
    }
    exposures = _jsonl(experiment.with_name("exposures.jsonl"))
    outcomes = _jsonl(experiment.with_name("outcomes.jsonl"))
    assert len(assignments) == len(outcomes) == 30
    assert set(assignments) > {row["user_id"] for row in exposures}
    assert all(
        assignments[row["user_id"]] == row["arm"] for row in exposures + outcomes
    )
    assert (
        report["groups"]["control"]["assigned"]
        + report["groups"]["treatment"]["assigned"]
        == 30
    )
    assert report["reached_planned_sample"] is False
    [extensions] = list((base / "search-extensions").glob("*/run.json"))
    metrics = json.loads(extensions.read_text())["metrics"]
    assert {row["strategy"] for row in metrics} == {
        "lexical_v1",
        "hybrid_v1",
        "fuzzy_v1",
        "personalized_v1",
    }
    assert all(row["p95_ms"] >= 0 for row in metrics if row["cases"])
    assert len({row["cases"] for row in metrics if row["slice"] == "all"}) == 1


def test_diagnostics_opt_in_labels_and_capacity(snapshot: Path, tmp_path: Path) -> None:
    collector = RequestDiagnostics(sample_limit=2)
    for timing in (100.0, 1.0, 2.0):
        collector.record("GET", "/test", 200, timing)
    [summary] = collector.snapshot()
    assert (summary.total, summary.latency_samples, summary.p95_ms) == (3, 2, 2)
    base = Settings(
        data_root=snapshot.parents[1], event_log=tmp_path / "standard.jsonl"
    )
    with TestClient(create_app(base)) as client:
        assert client.get("/v1/diagnostics").status_code == 404
    settings = Settings(
        data_root=base.data_root,
        event_log=tmp_path / "diagnostics.jsonl",
        diagnostics=True,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/v1/products/p_0000000").status_code == 200
        assert client.get("/v1/products/private-input").status_code == 404
        assert (
            client.get(
                "/v1/autocomplete", params={"prefix": "private-input"}
            ).status_code
            == 200
        )
        response = client.get("/v1/diagnostics")
        assert "private-input" not in response.text
        assert {(row["route"], row["status_family"]) for row in response.json()} == {
            ("/v1/products/{product_id}", "2xx"),
            ("/v1/products/{product_id}", "4xx"),
            ("/v1/autocomplete", "2xx"),
        }


def test_optional_dbt_models_reconcile_with_m5_warehouse(
    snapshot: Path, tmp_path: Path
) -> None:
    dbt = shutil.which("dbt")
    if dbt is None:
        pytest.skip("Run pytest with the opt-in dbt dependency group")
    source = refresh_analytics(snapshot, "tiny", 42, tmp_path, [])
    project = Path(__file__).resolve().parents[2] / "analytics" / "dbt"
    target = tmp_path / "target"
    output = tmp_path / "dbt.duckdb"
    environment = {
        **os.environ,
        "COMMERCE_DBT_WAREHOUSE": str(source),
        "COMMERCE_DBT_OUTPUT": str(output),
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
        "DBT_TARGET_PATH": str(target),
        "DBT_LOG_PATH": str(tmp_path / "logs"),
    }
    execution = subprocess.run(
        [dbt, "build", "--project-dir", str(project), "--profiles-dir", str(project)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert execution.returncode == 0, execution.stdout + execution.stderr
    results = json.loads((target / "run_results.json").read_text(encoding="utf-8"))[
        "results"
    ]
    assert len([row for row in results if row["status"] == "pass"]) >= 11
    [totals] = read_rows(
        source, "SELECT sum(queries) AS queries FROM mart_search_daily"
    )
    # dbt's own full-row equality test covers the attached views. Verify its output contains the model.
    [model] = read_rows(
        output,
        "SELECT count(*) AS models FROM information_schema.views WHERE table_name = 'search_daily'",
    )
    assert model["models"] == 1 and totals["queries"] > 0
