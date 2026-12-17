import json
import math
import shutil
import subprocess
import sysconfig
from pathlib import Path

from commerce_lab.data.manifest import snapshot_path, validate_snapshot
from commerce_lab.data.repository import read_training_baskets


def test_installed_cli_smoke_with_tiny_profile(tmp_path: Path) -> None:
    executable = shutil.which("commerce-lab", path=sysconfig.get_path("scripts"))
    assert executable is not None

    help_result = subprocess.run(
        [executable, "generate", "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--profile {tiny,demo,stress}" in help_result.stdout
    assert "--seed" in help_result.stdout

    missing = subprocess.run(
        [executable, "build-index", "--profile", "tiny"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing.returncode == 2
    assert "Run generate" in missing.stderr

    generated = subprocess.run(
        [executable, "generate", "--profile", "tiny", "--seed", "42"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Synthetic snapshot:" in generated.stdout
    directory = snapshot_path(tmp_path / "data", "tiny", 42)
    manifest = validate_snapshot(directory, "tiny", 42)

    built = subprocess.run(
        [executable, "build-index", "--profile", "tiny"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "100 products" in built.stdout
    assert str(manifest["dataset_version"]) in built.stdout

    search = subprocess.run(
        [
            executable,
            "search",
            "wireless headphones",
            "--profile",
            "tiny",
            "--in-stock",
            "--limit",
            "3",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(search.stdout)
    assert str(manifest["dataset_version"]) in payload["index_version"]
    ranking = payload["ranking"]
    assert ranking["strategy_id"] == "lexical_v1"
    assert len(ranking["hits"]) == 3 <= ranking["total_candidates"]
    assert all(math.isfinite(hit["score"]) for hit in ranking["hits"])
    assert ranking["hits"] == sorted(
        ranking["hits"], key=lambda hit: (-hit["score"], hit["item_id"])
    )

    complete = subprocess.run(
        [executable, "autocomplete", "WÍRE", "--profile", "tiny"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    suggestions = json.loads(complete.stdout)["suggestions"]
    assert any(item["term"] == "wireless headphones" for item in suggestions)
    assert all(item["term"].startswith("wire") for item in suggestions)

    anchor, companion, *_ = next(
        basket for basket in read_training_baskets(directory) if len(basket) >= 2
    )
    recommendations = subprocess.run(
        [executable, "recommend", anchor, "--profile", "tiny", "--limit", "10"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    related = json.loads(recommendations.stdout)
    assert related["strategy_id"] == "cooccurrence_v1"
    ids = [hit["product_id"] for hit in related["hits"]]
    assert companion in ids
    assert anchor not in ids
    assert len(ids) == len(set(ids))

    unknown = subprocess.run(
        [executable, "recommend", "missing", "--profile", "tiny"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert unknown.returncode == 2
    assert "Unknown product ID: missing" in unknown.stderr
