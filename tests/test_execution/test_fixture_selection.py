"""Fixture selection after collection (L4-4, Y67, Y96, Y139; before/after 3.11 cases 1 and 2)."""

from __future__ import annotations

import textwrap

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution._state import get_active_part_context
from testerkit.execution.connections import ConnectionIterator
from testerkit.pytest_plugin.helpers import unique_fixture_files
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_FIXTURE = "parts: [buck]\nconnections:\n  vout: {uut_pin: TP_VOUT, instrument_role: dmm}\n"


def _project(pytester: pytest.Pytester, test_source: str, *fixtures: str, yaml: str = "") -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_probe=test_source)
    if "phases:" not in yaml:
        yaml += "phases:\n  production:\n"
    (pytester.path / "testerkit.yaml").write_text("name: demo\n" + yaml)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench_01.yaml").write_text(
        "instruments:\n  dmm: {type: dmm, mock: true}\n"
    )
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "buck.yaml").write_text(
        "pins:\n  TP_VOUT: {designator: J1}\ncharacteristics:\n"
        "  vout: {function: dc_voltage, direction: output, unit: V, pin: TP_VOUT,"
        " bands: [{nominal: 3.3}]}\n"
    )
    (pytester.path / "fixtures").mkdir()
    for name in fixtures:
        (pytester.path / "fixtures" / f"{name}.yaml").write_text(_FIXTURE)


_PINS = "def test_wired(pins):\n    assert 'TP_VOUT' in pins\n"
_NO_WIRING = "def test_plain():\n    pass\n"


def _output(result: pytest.RunResult) -> str:
    return result.stdout.str() + result.stderr.str()


def test_one_fitting_fixture_is_chosen_and_announced(pytester: pytest.Pytester) -> None:
    """Case 1: one fixture, a step that takes ``pins``."""
    _project(pytester, _PINS, "bench")

    result = pytester.runpytest("--mock-instruments")

    assert result.ret == pytest.ExitCode.OK, _output(result)
    assert "fixture:  bench   (the only fixture that fits)" in _output(result)


def test_a_test_takes_a_role_of_the_implicitly_chosen_fixture(pytester: pytest.Pytester) -> None:
    """Y96, Y182: the fixture is chosen from a step's ``pins``; its built-in role is then
    an argument for any test."""
    _project(
        pytester,
        _PINS + "def test_role(mux):\n    assert mux is not None\n",
        "bench",
    )
    (pytester.path / "fixtures" / "bench.yaml").write_text(
        _FIXTURE + "instruments:\n  mux: {type: switch, mock: true}\n"
    )

    result = pytester.runpytest("--mock-instruments")

    assert result.ret == pytest.ExitCode.OK, _output(result)
    assert "fixture:  bench   (the only fixture that fits)" in _output(result)


def test_a_fixture_built_in_role_of_the_same_model_counts(pytester: pytest.Pytester) -> None:
    """B3-4: a station role and a fixture's built-in role of one unpinned model cannot be told
    apart; the fixture is chosen after collection, and the check still sees its roles."""
    _project(pytester, _PINS, "bench")
    for name in ("acme_a", "acme_b"):
        (pytester.path / "instruments").mkdir(exist_ok=True)
        (pytester.path / "instruments" / f"{name}.yaml").write_text(
            "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
        )
    (pytester.path / "stations" / "bench_01.yaml").write_text(
        "instruments:\n  dmm: {definition: acme_a, driver: x.Y}\n"
    )
    (pytester.path / "fixtures" / "bench.yaml").write_text(
        _FIXTURE + "instruments:\n  mux: {definition: acme_b, driver: x.Y}\n"
    )

    result = run_pytest(pytester)

    output = _output(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR, output
    assert "'dmm'" in output and "'mux'" in output and "M1" in output


def test_two_fitting_fixtures_stop_in_development_and_list_them(
    pytester: pytest.Pytester,
) -> None:
    """Case 2: a second fixture never silently picks one."""
    _project(pytester, _PINS, "bench", "bench_hv")

    result = pytester.runpytest("--mock-instruments")

    output = _output(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "more than one fixture fits" in output
    assert "bench" in output and "bench_hv" in output
    assert "--fixture-definition <id>" in output and "default_fixture" in output
    assert "Traceback" not in output


def test_two_fitting_fixtures_in_ci_fail_at_once_naming_use_auto_answers(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y218 (120): in CI the fixture choice has no timeout and nobody to answer it, so the run
    ends before any test, naming the flag that answers it and TESTERKIT_USE_AUTO_ANSWERS, which
    is not suggested."""
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    _project(pytester, _PINS, "bench", "bench_hv")
    # A phase other than development needs a clean working tree.
    (pytester.path / "conftest.py").write_text(
        "import testerkit.execution._git as git\ngit.commit_problems = lambda *a, **k: []\n"
    )

    result = run_pytest(pytester, "--test-phase=production", "--uut-serial-number=S1")

    output = _output(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR, output
    assert "--fixture-definition <id>" in output and "TESTERKIT_USE_AUTO_ANSWERS" in output
    assert "TESTERKIT_USE_AUTO_ANSWERS=1" not in output
    assert "Traceback" not in output
    assert "test_wired" not in output.replace("test_probe.py", ""), "no test ran"


def test_a_stop_at_the_fixture_question_is_reported_as_a_stop(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, _PINS, "bench", "bench_hv")
    # A phase other than development needs a clean working tree; the operator stops the run.
    (pytester.path / "conftest.py").write_text(
        "import testerkit.execution._git as git\ngit.commit_problems = lambda *a, **k: []\n"
        "import testerkit.pytest_plugin.helpers as helpers\n"
        "from testerkit.prompts.core import PromptStoppedError\n\n"
        "def _stop(*args, **kwargs):\n"
        "    raise PromptStoppedError('The run was stopped at prompt Which fixture')\n\n"
        "helpers.ask = _stop\n"
    )

    result = run_pytest(pytester, "--test-phase=production", "--uut-serial-number=S1")

    output = _output(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR, output
    assert "The run was stopped at prompt Which fixture" in output
    assert "more than one fixture fits" not in output


def test_no_step_needs_a_fixture_so_none_is_chosen(pytester: pytest.Pytester) -> None:
    _project(pytester, _NO_WIRING, "bench", "bench_hv")

    result = pytester.runpytest("--mock-instruments")

    assert result.ret == pytest.ExitCode.OK, _output(result)
    assert "fixture:" not in _output(result)


def test_a_characteristic_limit_runs_with_no_fixture_selected(pytester: pytest.Pytester) -> None:
    """A pin on a characteristic is a product fact, not a wiring demand."""
    _project(
        pytester,
        "def test_probe(request):\n    assert request.getfixturevalue('fixture_config') is None\n",
        "bench",
    )

    result = pytester.runpytest("--mock-instruments")

    assert result.ret == pytest.ExitCode.OK, _output(result)


def test_flag_names_the_fixture_and_wins_over_the_fit_rule(pytester: pytest.Pytester) -> None:
    _project(pytester, _PINS, "bench", "bench_hv")

    result = pytester.runpytest("--mock-instruments", "--fixture-definition=bench_hv")

    assert result.ret == pytest.ExitCode.OK, _output(result)
    assert "fixture:  bench_hv   (--fixture-definition)" in _output(result)


def test_default_fixture_is_announced(pytester: pytest.Pytester) -> None:
    _project(pytester, _NO_WIRING, "bench", "bench_hv", yaml="default_fixture: bench\n")

    result = pytester.runpytest("--mock-instruments")

    assert result.ret == pytest.ExitCode.OK, _output(result)
    assert "fixture:  bench   (default_fixture)" in _output(result)


@pytest.mark.parametrize(
    ("args", "yaml"),
    [(["--fixture-definition=ghost"], ""), ([], "default_fixture: ghost\n")],
    ids=["flag", "default_fixture"],
)
def test_a_name_that_matches_no_file_stops(
    pytester: pytest.Pytester, args: list[str], yaml: str
) -> None:
    _project(pytester, _NO_WIRING, "bench", yaml=yaml)

    result = pytester.runpytest("--mock-instruments", *args)

    output = _output(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "ghost" in output and "bench" in output and "Fix:" in output


def test_a_step_needing_a_fixture_with_none_fitting_names_the_step(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, _PINS)

    result = pytester.runpytest("--mock-instruments")

    output = _output(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "test_probe.py::test_wired" in output
    assert "needs a fixture" in output


def test_characteristics_marker_alone_never_forces_a_fixture(pytester: pytest.Pytester) -> None:
    """Y139: a part never forces a fixture; a part-only project runs with none."""
    _project(
        pytester,
        "import pytest\n\n"
        "@pytest.mark.testerkit_characteristics('vout')\n"
        "def test_marked():\n"
        "    pass\n",
    )

    result = pytester.runpytest("--mock-instruments")

    assert result.ret == pytest.ExitCode.OK, _output(result)
    assert "needs a fixture" not in _output(result)
    assert "fixture:" not in _output(result)


def test_connection_names_select_but_explicit_channels_do_not(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        "import pytest\n\n"
        "@pytest.mark.testerkit_connections(dmm=['1'])\n"
        "def test_channels(context):\n"
        "    for _ in context.connections:\n"
        "        pass\n",
        "bench",
    )

    result = pytester.runpytest("--mock-instruments")

    assert "fixture:" not in _output(result)


def test_all_channels_need_a_fixture(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        "import pytest\n\n"
        "@pytest.mark.testerkit_connections(dmm='all')\n"
        "def test_all(context):\n"
        "    for _ in context.connections:\n"
        "        pass\n",
        "bench",
    )

    result = pytester.runpytest("--mock-instruments")

    assert "fixture:  bench   (the only fixture that fits)" in _output(result)


def test_headless_non_development_phase_with_two_fits_is_the_same_error(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, _PINS, "bench", "bench_hv")
    pytester.runpytest_subprocess  # noqa: B018 - asking needs a tty; headless must fail alike

    result = run_pytest(pytester, "--test-phase=production", "--uut-serial-number=S1")

    output = _output(result)
    assert result.ret != pytest.ExitCode.OK
    assert "more than one fixture fits" in output


def test_iterating_connections_with_no_fixture_selected_is_an_error() -> None:
    iterator = ConnectionIterator([], no_fixture_for=["vout"])

    with pytest.raises(ConfigError, match="no fixture is selected"):
        iter(iterator)


def test_none_fits_names_each_fixtures_reason(pytester: pytest.Pytester) -> None:
    """Y96: a fixture that is dropped says why, so a typo is not a mystery."""
    _project(pytester, _PINS, "bench")
    (pytester.path / "fixtures" / "typo.yaml").write_text(
        "parts: [ghost]\nconnections:\n  vout: {uut_pin: TP_VOUT, instrument_role: dmm}\n"
    )
    (pytester.path / "fixtures" / "bench.yaml").write_text(
        "parts: [buck]\nconnections:\n  vout: {uut_pin: NOPE, instrument_role: dmm}\n"
    )

    result = pytester.runpytest("--mock-instruments")

    output = _output(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "typo" in output and "ghost" in output
    assert "bench" in output and "NOPE" in output


def test_one_fixture_id_in_two_search_roots_is_a_duplicate_error(tmp_path) -> None:
    first = tmp_path / "a"
    second = tmp_path / "b"
    for root in (first, second):
        (root / "fixtures").mkdir(parents=True)
        (root / "fixtures" / "bench.yaml").write_text("connections: {}\n")

    with pytest.raises(ConfigError, match="bench"):
        unique_fixture_files([first, second])


def test_no_part_stays_active_after_a_session_ends(pytester: pytest.Pytester) -> None:
    """The session that makes a part active hands back the one that was active before it."""
    _project(pytester, _PINS, "bench")
    before = get_active_part_context()

    result = pytester.runpytest("--mock-instruments")

    assert result.ret == pytest.ExitCode.OK, _output(result)
    assert get_active_part_context() is before
