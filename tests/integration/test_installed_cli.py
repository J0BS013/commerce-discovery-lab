import shutil
import subprocess
import sysconfig
from pathlib import Path

from commerce_lab.data.manifest import snapshot_path, validate_snapshot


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
