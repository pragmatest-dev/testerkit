"""Run settings from a profile: the profile line, the F-9 tip, and the phase, mock and
auto-confirm orders (flag, then environment, then profile)."""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # The suite runs with the auto-confirm switch on; these tests decide it themselves.
    for name in (
        "TESTERKIT_USE_AUTO_ANSWERS",
        "TESTERKIT_MOCK_INSTRUMENTS",
        "TESTERKIT_TEST_PHASE",
        "TESTERKIT_TEST_PROFILE",
    ):
        monkeypatch.delenv(name, raising=False)


def _project(pytester: pytest.Pytester, profile: str | None, **project: str) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok="def test_ok():\n    pass\n")
    extra = "".join(f"{key}: {value}\n" for key, value in project.items())
    extra += "phases:\n  production:\n  validation:\n"
    (pytester.path / "testerkit.yaml").write_text(f"name: demo\n{extra}")
    if profile is not None:
        (pytester.path / "profiles").mkdir(exist_ok=True)
        (pytester.path / "profiles" / "prod.yaml").write_text(textwrap.dedent(profile))


def _header(pytester: pytest.Pytester, *args: str) -> str:
    result = run_pytest(pytester, "--collect-only", *args)
    return result.stdout.str() + result.stderr.str()


def test_profile_line_names_the_flag(pytester: pytest.Pytester) -> None:
    _project(pytester, "test_phase: production\n")
    assert "profile:  prod   (--test-profile)" in _header(pytester, "--test-profile=prod")


def test_profile_line_names_default_profile(pytester: pytest.Pytester) -> None:
    _project(pytester, "test_phase: production\n", default_profile="prod")
    assert "profile:  prod   (default_profile)" in _header(pytester)


@pytest.mark.parametrize(
    ("args", "expected", "source"),
    [
        ((), "lab", "TESTERKIT_TEST_PROFILE"),
        (("--test-profile=prod",), "prod", "--test-profile"),
        (("--no-test-profile",), None, None),
    ],
)
def test_profile_flags_override_the_environment_and_project_default(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    args: tuple[str, ...],
    expected: str | None,
    source: str | None,
) -> None:
    _project(pytester, "test_phase: production\n", default_profile="prod")
    (pytester.path / "profiles" / "lab.yaml").write_text("description: lab\n")
    monkeypatch.setenv("TESTERKIT_TEST_PROFILE", "lab")
    pytester.makeconftest(
        """
        from testerkit.execution._state import get_active_profile_name

        def pytest_collection_finish(session):
            print(f"selected={get_active_profile_name()!r}")
        """
    )
    result = run_pytest(pytester, "--collect-only", "-s", *args)
    assert result.ret == pytest.ExitCode.OK
    out = result.stdout.str()
    assert f"selected={expected!r}" in out
    if source:
        assert f"profile:  {expected}   ({source})" in out
    else:
        assert "profile:  " not in out


@pytest.mark.parametrize("named", [("--test-profile=prod",), ("--test-profile", "prod")])
@pytest.mark.parametrize("disable_first", [False, True])
def test_conflicting_profile_flags_are_a_usage_error(
    pytester: pytest.Pytester, named: tuple[str, ...], disable_first: bool
) -> None:
    _project(pytester, "test_phase: production\n")
    args = ("--no-test-profile", *named) if disable_first else (*named, "--no-test-profile")
    result = run_pytest(pytester, "--collect-only", *args)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    error = result.stderr.str()
    assert "--test-profile" in error and "--no-test-profile" in error


def test_profile_files_without_a_selection_print_the_tip(pytester: pytest.Pytester) -> None:
    _project(pytester, "test_phase: production\n")
    out = _header(pytester)
    assert "no profile (available: prod" in out
    assert "profile:  " not in out


def test_no_profile_files_print_nothing_about_profiles(pytester: pytest.Pytester) -> None:
    _project(pytester, None)
    out = _header(pytester)
    assert "\nprofile:" not in out


def test_a_flag_naming_a_different_phase_than_the_profile_is_an_error(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, "test_phase: production\n")
    result = run_pytest(pytester, "--test-profile=prod", "--test-phase=validation")
    out = result.stdout.str() + result.stderr.str()
    assert result.ret != 0
    assert "conflicts with profile 'prod'" in out


def _launch(pytester: pytest.Pytester, *args: str) -> str:
    """Run for real: what a launch is refused for is only said then."""
    result = run_pytest(pytester, *args)
    return result.stdout.str() + result.stderr.str()


def test_a_profile_with_mocks_is_refused_in_its_phase(pytester: pytest.Pytester) -> None:
    _project(pytester, "test_phase: production\nmock_instruments: true\n")
    out = _launch(pytester, "--test-profile=prod")
    assert "phase 'production': the run does not start" in out
    assert "mock instruments are on" in out


def test_the_mock_flag_beats_the_profile(pytester: pytest.Pytester) -> None:
    _project(pytester, "test_phase: production\nmock_instruments: true\n")
    out = _launch(pytester, "--test-profile=prod", "--no-mock-instruments")
    assert "mock instruments are on" not in out


def test_the_mock_environment_beats_the_profile(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, "test_phase: production\nmock_instruments: true\n")
    monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "0")
    assert "mock instruments are on" not in _launch(pytester, "--test-profile=prod")


def test_the_profile_beats_testerkit_yaml_for_mocks(pytester: pytest.Pytester) -> None:
    _project(pytester, "test_phase: production\nmock_instruments: false\n", mock_instruments="true")
    assert "mock instruments are on" not in _launch(pytester, "--test-profile=prod")


def test_profile_use_auto_answers_is_on_unless_the_environment_says_off(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, "test_phase: production\nuse_auto_answers: true\n")
    assert "auto answers are on" in _launch(pytester, "--test-profile=prod")
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "0")
    assert "auto answers are on" not in _launch(pytester, "--test-profile=prod")


def test_profile_id_is_recorded_on_the_run(pytester: pytest.Pytester) -> None:
    # Covered end to end in tests/test_execution/test_run_profile_id.py; here the profile
    # in effect is the one the header names.
    _project(pytester, "test_phase: development\n")
    assert "profile:  prod" in _header(pytester, "--test-profile=prod")
