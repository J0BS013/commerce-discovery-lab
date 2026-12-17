import pytest

from commerce_lab.cli import main


def test_no_command_shows_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0

    output = capsys.readouterr()
    for command in (
        "generate",
        "build-index",
        "recommend",
        "evaluate",
        "benchmark",
        "analytics-refresh",
    ):
        assert command in output.out
    assert output.err == ""


def test_generate_rejects_unknown_profile(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["generate", "--profile", "unknown"])

    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
