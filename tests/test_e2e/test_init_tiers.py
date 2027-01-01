"""End-to-end tests for ``testerkit init`` tiers.

Each case scaffolds a tier into a fresh directory, then runs ``pytest`` in it
as a subprocess the way ``test_examples.py`` runs a chapter. Bringup and bench
``testerkit.yaml`` files carry ``data_dir: data``, which wins over the
``TESTERKIT_HOME`` fallback, so the subprocess's run files and store daemons
stay inside the scaffold. The subprocess gets an empty ``TESTERKIT_HOME`` so
a run that escaped to the global store would show up there. The daemons the
subprocess leaves behind are stopped when the case ends.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli.root import main
from testerkit.init import init_project


@pytest.fixture
def scaffold(tmp_path: Path, stop_scratch_project_daemons: None) -> Path:
    """A fresh project directory; daemons started inside it stop at teardown."""
    project = tmp_path / "proj"
    project.mkdir()
    return project


def _run_pytest(cwd: Path, home: Path) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "pytest", "--no-cov", "-q", "--tb=short"]
    env = {**os.environ, "TESTERKIT_HOME": str(home)}
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=180)


def test_bringup_scaffold_passes_and_keeps_runs_local(scaffold: Path, tmp_path: Path) -> None:
    """A fresh bringup scaffold passes ``pytest`` and writes its runs to ``<scaffold>/data/``."""
    init_project(scaffold, git=False, tier="bringup", name="proj")
    global_home = tmp_path / "global_home"
    global_home.mkdir()

    result = _run_pytest(scaffold, global_home)

    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    run_files = list((scaffold / "data" / "runs").rglob("*.parquet"))
    assert run_files, "the run's files should appear under <scaffold>/data/runs"
    assert not list(global_home.rglob("*.parquet")), "no run should reach the global store"


def test_bench_scaffold_passes_with_the_only_station(scaffold: Path, tmp_path: Path) -> None:
    """A fresh bench scaffold passes ``pytest`` with no flags, names its station in the header
    and keeps its runs in ``<scaffold>/data/``."""
    init_project(scaffold, git=False, tier="bench", name="proj")
    global_home = tmp_path / "global_home"
    global_home.mkdir()

    result = _run_pytest(scaffold, global_home)

    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    assert "station:  starter   (the only station definition)" in result.stdout
    assert "part:  example_part   (the only part definition)" in result.stdout
    assert "sequence:  example   (default_sequence)" in result.stdout
    assert list((scaffold / "data" / "runs").rglob("*.parquet"))
    assert not list(global_home.rglob("*.parquet")), "no run should reach the global store"


def test_factory_scaffold_passes_and_prints_the_profile_tip(scaffold: Path, tmp_path: Path) -> None:
    """A fresh factory scaffold passes bare ``pytest``; no profile is selected, so the header
    names the two profiles and how to pick one."""
    init_project(scaffold, git=False, tier="factory", name="proj")
    global_home = tmp_path / "global_home"
    global_home.mkdir()

    result = _run_pytest(scaffold, global_home)

    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    assert "no profile (available:" in result.stdout
    assert "--test-profile <name>" in result.stdout
    assert list((scaffold / "data" / "runs").rglob("*.parquet"))
    assert not list(global_home.rglob("*.parquet")), "no run should reach the global store"


@pytest.mark.parametrize("tier", ["bringup", "bench", "factory"])
def test_each_tier_validates_runs_a_new_test_and_refuses_another(
    scaffold: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tier: str
) -> None:
    """``validate`` accepts the scaffold, the "Next" command of ``test new`` runs the new
    test, and ``init`` of another tier changes nothing."""
    init_project(scaffold, git=False, tier=tier, name="proj")
    monkeypatch.chdir(scaffold)
    validated = CliRunner().invoke(main, ["validate"])
    assert validated.exit_code == 0, validated.output

    # A tier with a station has instruments to name at the prompt.
    roles = "\n" if tier == "bringup" else "psu, dmm\n"
    created = CliRunner().invoke(main, ["test", "new", "extra"], input=roles)
    command = created.output.split("Next: ")[1].split()
    global_home = tmp_path / "global_home"
    global_home.mkdir()
    env = {**os.environ, "TESTERKIT_HOME": str(global_home)}
    result = subprocess.run(
        [sys.executable, "-m", *command, "--no-cov", "-v"],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"{command}\n{result.stdout}\n{result.stderr}"
    assert "test_extra PASSED" in result.stdout
    assert "PytestReturnNotNoneWarning" not in (scaffold / "pyproject.toml").read_text()
    assert "should return None" not in result.stdout

    files = {
        p: p.read_bytes() for p in scaffold.rglob("*") if p.is_file() and "data" not in p.parts
    }
    for other in {"bringup", "bench", "factory"} - {tier}:
        refused = CliRunner().invoke(main, ["init", "--tier", other, "--no-input"])
        assert refused.exit_code != 0
        assert f"of tier {tier}" in refused.output
    assert {p: p.read_bytes() for p in files} == files
    assert not (scaffold / "stations" / "starter.yaml").exists() or tier != "bringup"


def test_init_inside_a_repository_makes_no_second_one(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(["git", "init", str(tmp_path)], env=env, check=True, capture_output=True)
    project = tmp_path / "proj"
    project.mkdir()

    result = init_project(project, tier="bringup", name="proj")

    assert not result["git_initialized"]
    assert not (project / ".git").exists()
    assert "uv.lock" not in (project / ".gitignore").read_text()


def test_discover_says_what_it_searched_and_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "testerkit.instruments.discovery.discover_and_identify",
        lambda protocols, **_: {"visa": [("GPIB0::1::INSTR", None)]},
    )

    result = CliRunner().invoke(
        main, ["init", "--tier", "bench", "--discover", "--no-git", "--no-input"]
    )

    assert result.exit_code == 0, result.output
    assert "Searching for instruments over VISA" in result.output
    assert "VISA: Found 1 instrument(s)" in result.output
    assert "No station file was written" in result.output


@pytest.mark.parametrize("change", ["no validation.yaml", "renamed starter.yaml", "no tier"])
def test_init_adds_to_a_project_that_has_no_other_tier(tmp_path: Path, change: str) -> None:
    if change == "no tier":
        (tmp_path / "testerkit.yaml").write_text("name: proj\n")
        tier = "bench"
    elif change == "no validation.yaml":
        init_project(tmp_path, git=False, tier="factory", name="proj")
        (tmp_path / "profiles" / "validation.yaml").unlink()
        tier = "factory"
    else:
        init_project(tmp_path, git=False, tier="bench", name="proj")
        (tmp_path / "stations" / "starter.yaml").rename(tmp_path / "stations" / "mine.yaml")
        (tmp_path / "sequences" / "example.yaml").unlink()
        tier = "bench"

    init_project(tmp_path, git=False, tier=tier, name="proj")

    if change == "renamed starter.yaml":
        assert not (tmp_path / "stations" / "starter.yaml").exists()
        assert (tmp_path / "sequences" / "example.yaml").exists()
    else:
        assert (tmp_path / "stations" / "starter.yaml").exists()


def test_the_refusal_names_the_option_and_takes_any_conftest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    init_project(tmp_path, git=False, tier="bringup", name="proj")
    monkeypatch.chdir(tmp_path)
    with (tmp_path / "tests" / "conftest.py").open("ab") as conftest:
        conftest.write(b"# \xb5\n")

    refused = CliRunner().invoke(main, ["init", "--starter", "--discover", "--no-input"])

    assert refused.exit_code != 0
    assert "--starter" in refused.output and "of tier bringup" in refused.output
    assert "Searching" not in refused.output
    assert "Traceback" not in refused.output


def test_test_new_writes_nothing_when_the_project_file_does_not_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: proj\nno_such_key: 1\n")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(main, ["test", "new", "extra"], input="\n")

    assert result.exit_code != 0
    assert not (tmp_path / "tests" / "test_extra.py").exists()


def test_init_beside_the_users_own_files_writes_no_second_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second station would stop ``pytest``; the example files that go with the starter
    station are left out with it."""
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "mine.yaml").write_text("instruments: {}\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(main, ["init", "--tier", "bench", "--no-git", "--no-ai"])
    assert result.exit_code == 0, result.output
    assert "No example test was added" in result.output
    assert "test new first" in result.output

    assert sorted(p.name for p in (tmp_path / "stations").iterdir()) == ["mine.yaml"]
    for left_out in ("fixtures/example_fixture.yaml", "sequences/example.yaml"):
        assert not (tmp_path / left_out).exists()
    assert not (tmp_path / "tests" / "test_example.py").exists()
    assert CliRunner().invoke(main, ["validate"]).exit_code == 0
