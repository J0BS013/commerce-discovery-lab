import shutil
import subprocess
import sysconfig
from pathlib import Path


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

    result = subprocess.run(
        [executable, "generate", "--profile", "tiny", "--seed", "42"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "not implemented in Milestone M0" in result.stderr
    assert list(tmp_path.iterdir()) == []
