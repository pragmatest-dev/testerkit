"""A command that cannot do its work says so in one line, and ``asset cal`` names the file to
commit."""

from __future__ import annotations

import socket
import subprocess
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from testerkit.cli import main, serve_cmd
from testerkit.execution import _git


def test_prune_without_a_project_is_refused_in_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    data = str(tmp_path / "data")
    args = ["data", "prune", "--store", "all", "--older-than", "30d", "--dry-run"]

    result = CliRunner().invoke(main, [*args, "--data-dir", data])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit), result.exception
    (line,) = result.stderr.splitlines()
    assert line.startswith("Error: Refusing to prune: ") and "testerkit.yaml" in line


def test_serve_checks_the_port_before_it_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    def started(*args: object) -> None:
        raise AssertionError("serve started")

    monkeypatch.setattr(serve_cmd, "_run_server", started)
    monkeypatch.setattr(serve_cmd, "write_serve_state", started)
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]

        result = CliRunner().invoke(main, ["serve", "--port", str(port)])

    assert result.exit_code == 1
    (line,) = result.stderr.splitlines()
    assert f"Port {port}" in line and "--port" in line, line


def test_serve_leaves_out_an_address_this_computer_does_not_have(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    away = (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("192.0.2.1", 0))  # no computer has it
    here = (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 0))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [away, here])
    serve_cmd._check_port("bench", 0)

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [away])
    with pytest.raises(click.ClickException, match="--host"):
        serve_cmd._check_port("bench", 0)


@pytest.mark.parametrize("tracked", [True, False])
def test_asset_cal_names_a_tracked_file_to_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tracked: bool
) -> None:
    for folder, name, text in (
        (".", "testerkit.yaml", "name: demo\n"),
        ("instruments", "psu.yaml", "manufacturer: Generic\nmodel: PSU\ntype: psu\n"),
        ("assets", "psu_1.yaml", "instrument: psu\nserial_number: '1'\n"),
    ):
        (tmp_path / folder).mkdir(exist_ok=True)
        (tmp_path / folder / name).write_text(text)
    monkeypatch.chdir(tmp_path)

    def git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
        assert args == ("ls-files", "--error-unmatch", "--", "psu_1.yaml")
        assert cwd.resolve() == (tmp_path / "assets").resolve()
        return subprocess.CompletedProcess(args, 0 if tracked else 1, "", "")

    monkeypatch.setattr(_git, "_run_git", git)

    result = CliRunner().invoke(main, ["asset", "cal", "psu_1", "--due", "2030-01-01"])

    assert result.exit_code == 0, result.output
    assert ("assets/psu_1.yaml" in result.output) is tracked, result.output
    assert ("Commit" in result.output) is tracked, result.output


def test_testerkit_test_alone_says_to_run_pytest() -> None:
    result = CliRunner().invoke(main, ["test"])

    assert result.exit_code == 0, result.output
    assert "run with pytest" in result.output
    assert "testerkit test new NAME" in result.output


def test_a_test_file_given_to_testerkit_test_is_a_usage_error_with_the_hint() -> None:
    result = CliRunner().invoke(main, ["test", "tests/test_x.py"])

    assert result.exit_code == 2
    assert "No such command 'tests/test_x.py'." in result.stderr
    assert "run with pytest" in result.stderr


@pytest.mark.parametrize(
    ("typed", "new"),
    [
        (["new-test", "output_voltage"], "testerkit test new output_voltage"),
        (["new-test", "--help"], "testerkit test new --help"),
        (["new-test"], "testerkit test new"),
    ],
)
def test_the_old_command_gives_the_new_one(typed: list[str], new: str) -> None:
    result = CliRunner().invoke(main, typed)

    assert result.exit_code == 2
    assert f"is now: {new}" in result.stderr
    assert "new-test" not in CliRunner().invoke(main, ["--help"]).output
