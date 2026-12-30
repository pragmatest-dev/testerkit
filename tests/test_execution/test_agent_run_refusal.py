"""E5, in the run: an agent-started run turns auto-confirm on with real instruments only when
the instruments are mocked.

The launch refuses what it can see; the run applies the same rule to the settings pytest
resolved (ini ``addopts`` included) before anything connects or is reserved. The launch marks
an agent's run with ``_TESTERKIT_STARTED_BY``. A person's run is never checked.

Pytester subprocess runs write to the project data dir; each takes a unique ``--uut-serial-number``.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.execution.agent_launch import REFUSAL_PROBLEM, STARTED_BY_ENV
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_reserve_before_setup import (
    _OPPOSITE,
    _SITES,
    _TWO_ROUTED,
    Project,
    _roles,
    _serials,
)

pytest_plugins = ["pytester"]


def _project(pytester: pytest.Pytester, *, addopts: str = "", profile: str | None = None) -> None:
    default = "default_profile: bench\n" if profile else ""
    (pytester.path / "testerkit.yaml").write_text(f"name: demo\n{default}")
    if profile:
        (pytester.path / "profiles").mkdir()
        (pytester.path / "profiles" / "bench.yaml").write_text(profile)
    pytester.makeini(
        "[pytest]\n"
        f"addopts = -p no:testerkit -p testerkit.pytest_plugin {addopts}\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    pytester.makepyfile(test_ok="def test_ok():\n    pass\n")


def _run(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    *args: str,
    agent: bool = True,
    env_confirm: str | None = None,
) -> pytest.RunResult:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    monkeypatch.delenv("TESTERKIT_TEST_PROFILE", raising=False)
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    if env_confirm:
        monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", env_confirm)
    if agent:
        monkeypatch.setenv(STARTED_BY_ENV, "agent")
    else:
        monkeypatch.delenv(STARTED_BY_ENV, raising=False)
    return run_pytest(pytester, *args, f"--uut-serial-number=agent-{uuid4().hex}")


def _refused(result: pytest.RunResult, source: str) -> None:
    assert result.ret == pytest.ExitCode.USAGE_ERROR, result.stdout.str()
    text = result.stderr.str() + result.stdout.str()
    assert REFUSAL_PROBLEM in text and source in text, text
    assert "Fix:" in text
    assert "passed" not in result.stdout.str()


def test_the_flag_is_refused_with_real_instruments(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester)
    _refused(_run(pytester, monkeypatch, "--use-auto-answers"), "request's `use_auto_answers`")


def test_ini_addopts_use_auto_answers_is_refused(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, addopts="--use-auto-answers")
    _refused(_run(pytester, monkeypatch), "addopts")


def test_the_inherited_env_is_refused_and_named(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester)
    _refused(_run(pytester, monkeypatch, env_confirm="1"), "TESTERKIT_USE_AUTO_ANSWERS")


def test_a_profile_chosen_by_ini_addopts_is_refused(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, addopts="--test-profile=bench", profile="use_auto_answers: true\n")
    _refused(_run(pytester, monkeypatch), "profile 'bench'")


def test_the_default_profile_is_refused(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, profile="use_auto_answers: true\n")
    _refused(_run(pytester, monkeypatch), "profile 'bench'")


@pytest.mark.parametrize(
    ("addopts", "args", "profile"),
    [
        ("", ("--use-auto-answers", "--mock-instruments"), None),
        ("--mock-instruments --use-auto-answers", (), None),
        ("--use-auto-answers", ("--mock-instruments",), None),
        ("", (), "use_auto_answers: true\nmock_instruments: true\n"),
        ("--test-profile=bench", (), "use_auto_answers: true\nmock_instruments: true\n"),
    ],
    ids=["flags", "ini-flags", "ini-auto-flag-mock", "profile-default", "profile-by-ini"],
)
def test_mock_instruments_lift_the_refusal(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    addopts: str,
    args: tuple[str, ...],
    profile: str | None,
) -> None:
    _project(pytester, addopts=addopts, profile=profile)
    result = _run(pytester, monkeypatch, *args)
    assert result.ret == 0, result.stdout.str() + result.stderr.str()
    result.assert_outcomes(passed=1)


def test_a_person_keeps_use_auto_answers_on_real_instruments(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, addopts="--use-auto-answers")
    result = _run(pytester, monkeypatch, agent=False)
    assert result.ret == 0, result.stdout.str() + result.stderr.str()


def test_an_agent_run_without_use_auto_answers_is_not_refused(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester)
    assert _run(pytester, monkeypatch).ret == 0


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path, uuid4().hex[:8])


def test_a_multi_site_launch_is_refused_once_before_any_site_starts(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    project.station(_roles(project))
    project.write("fixture.yaml", _TWO_ROUTED + _SITES)
    project.write("test_body.py", _OPPOSITE)
    code, text = project.launch(
        "test_body.py",
        "fixture.yaml",
        _serials(project, 2),
        {STARTED_BY_ENV: "agent"},
        ("--use-auto-answers",),
    ).finish()
    assert code == pytest.ExitCode.USAGE_ERROR, text
    assert text.count(REFUSAL_PROBLEM) == 1, text
    assert "site[" not in text and "worker" not in text.lower(), text
