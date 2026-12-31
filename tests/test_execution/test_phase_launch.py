"""A launch is held to its phase's policies before anything connects, and a rehearsal is held to
the same rules, saved in that phase and marked a rehearsal (phases design rules 2, 5, 7, 8, 9)."""

from __future__ import annotations

import json
import textwrap
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.value_sources import (
    VALUE_SOURCES_ENV,
    SourceWord,
    encode_value_sources,
)
from tests.test_api.test_match_api import _BANDED_INSTRUMENT
from tests.test_execution.inner_run import INI, run_pytest
from tests.test_execution.test_bands_covered import _GAP_PART
from tests.test_execution.test_sequence_run import read_back

pytest_plugins = ["pytester"]

_FUTURE = (datetime.now(UTC) + timedelta(days=200)).date().isoformat()
_PAST = (datetime.now(UTC) - timedelta(days=10)).date().isoformat()

# Committed, as far as the launch can tell; no question is expected unless a test asks for one.
_COMMITTED = textwrap.dedent(
    """
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.commit_problems = lambda *args, **kwargs: []

    def _fail(config):
        raise AssertionError(f"asked: {config.message!r}")

    set_prompt_handler(_fail)
    """
)

_DRIVERS = textwrap.dedent(
    """
    class Dmm:
        manufacturer = "Acme"
        model = "M1"
        serial = "SN-1"

        def __init__(self, resource_name=""):
            pass

        def disconnect(self):
            pass
    """
)

_TESTS = textwrap.dedent(
    """
    def test_limit(verify):
        verify("v_rail", 3.3)

    def test_link(measure):
        measure("scratch", 1.0)
    """
)


@pytest.fixture(autouse=True)
def _no_outer_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "TESTERKIT_USE_AUTO_ANSWERS",
        "TESTERKIT_TEST_PHASE",
        "TESTERKIT_MOCK_INSTRUMENTS",
    ):
        monkeypatch.delenv(name, raising=False)


# An operator who gives no answer. Without a handler a question waits for a person, forever.
_NO_ANSWER = _COMMITTED.replace('raise AssertionError(f"asked: {config.message!r}")', 'return ""')


def _write(pytester: pytest.Pytester, path: str, text: str) -> None:
    target = pytester.path / path
    target.parent.mkdir(exist_ok=True)
    target.write_text(text)


def _project(
    pytester: pytest.Pytester,
    production: str = "",
    *,
    conftest: str = _COMMITTED,
    extra: str = "",
    cal_due: str = _FUTURE,
    station: bool = True,
) -> None:
    pytester.makeini(INI)
    settings = "".join(f"    {line}\n" for line in production.split(";") if line)
    _write(pytester, "testerkit.yaml", f"name: demo\nphases:\n  production:\n{settings}{extra}")
    _write(pytester, "conftest.py", conftest)
    _write(pytester, "test_rail.py", _TESTS)
    if station:
        _write(pytester, "drivers.py", _DRIVERS)
        _write(pytester, "instruments/acme_m1.yaml", "manufacturer: Acme\nmodel: M1\ntype: dmm\n")
        # A resource lock is machine-global: a name of its own keeps a parallel run's lock off.
        _write(
            pytester,
            "stations/bench.yaml",
            "instruments:\n  dmm:\n    definition: acme_m1\n    driver: drivers.Dmm\n"
            f"    resource_name: R-{uuid.uuid4().hex}\n",
        )
        _write(
            pytester,
            "assets/dmm_sn1.yaml",
            f"instrument: acme_m1\nserial_number: SN-1\ncal_due: {cal_due}\n",
        )


def _rehearse(
    pytester: pytest.Pytester, *args: str, **kwargs: bool
) -> tuple[pytest.RunResult, str]:
    result = run_pytest(
        pytester, "--test-phase=production", "--rehearse", "-W", "ignore", *args, **kwargs
    )
    return result, "\n".join(result.outlines + result.errlines)


def _refused(result: pytest.RunResult, text: str, *expected: str) -> None:
    assert result.ret == pytest.ExitCode.USAGE_ERROR, text
    assert "passed" not in text, text
    for part in expected:
        assert part in text, text


def test_every_problem_known_at_launch_is_listed_together(pytester: pytest.Pytester) -> None:
    """Mocks of each kind, auto-confirm, uncommitted files, a step left out and rules that
    need a part, in one refusal."""
    _project(
        pytester,
        "require_characteristics: true;require_band_coverage: true",
        conftest="",
    )
    station = pytester.path / "stations" / "bench.yaml"
    station.write_text(station.read_text() + "    mock: true\n")
    _write(
        pytester,
        "test_rail.py",
        "def test_volts(dmm):\n    pass\n\ndef test_ripple(dmm):\n    pass\n",
    )
    _write(
        pytester,
        "sequences/seq.yaml",
        "steps:\n  - name: volts\n    test: test_rail.py::test_volts\n"
        "    mocks:\n      - {target: dmm.serial, return_value: x}\n"
        "  - name: other\n    test: test_rail.py::test_ripple\n",
    )
    result, text = _rehearse(
        pytester,
        "--sequence=seq",
        "--station-definition=bench",
        "--use-auto-answers",
        "-k",
        "volts",
    )
    _refused(
        result,
        text,
        "rehearsal of 'production'",
        "mocked in station 'bench': dmm",
        "tests mock dmm.serial",
        "auto answers are on",
        "policy 'require_committed_files' (built in): the test files are not committed",
        "policy 'require_all_steps' (built in): steps were left out: other",
        "policy 'require_characteristics' (testerkit.yaml:4): no part is selected",
        "policy 'require_band_coverage' (testerkit.yaml:5): no part is selected",
    )
    result, text = _rehearse(pytester, "--station-definition=bench", "--mock-instruments")
    _refused(result, text, "mock instruments are on (--mock-instruments")


@pytest.mark.parametrize(
    ("setting", "args", "expected"),
    [
        ("", (), "no unit serial was supplied, and policy 'require_uut_serial_number'"),
        (
            "require_fixture_serial_number: true",
            ("--fixture-definition=jig", "--uut-serial-number=A1"),
            "policy 'require_fixture_serial_number' (testerkit.yaml:4)",
        ),
        (
            "require_band_coverage: true",
            ("--station-definition=bench", "--uut-serial-number=A1"),
            "dmm dc_voltage_input voltage: unspecified",
        ),
    ],
    ids=["unit-serial", "fixture-serial", "bands"],
)
def test_a_rehearsal_is_refused_by_the_phase_it_rehearses(
    pytester: pytest.Pytester, setting: str, args: tuple[str, ...], expected: str
) -> None:
    _project(
        pytester,
        setting,
        conftest=_NO_ANSWER,
    )
    _write(pytester, "fixtures/jig.yaml", "name: Jig\nserialized: true\n")
    if "band" in setting:
        _write(pytester, "instruments/acme_m1.yaml", _BANDED_INSTRUMENT)
        _write(pytester, "parts/board.yaml", _GAP_PART)
    result, text = _rehearse(pytester, *args)
    _refused(result, text, expected)


def test_a_phase_may_allow_mocks_and_auto_answers_and_is_saved_as_that_phase(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, "require_real_hardware: false;require_operator_answers: false")
    _write(pytester, "test_rail.py", "def test_x(measure):\n    measure('v', 1.0)\n")
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester,
        "--test-phase=production",
        "--station-definition=bench",
        f"--uut-serial-number={serial}",
        "--mock-instruments",
        "--use-auto-answers",
    )
    result.assert_outcomes(passed=1)
    text = "\n".join(result.outlines)
    assert "(phases.production.require_real_hardware): mocks are allowed" in text
    assert "(phases.production.require_operator_answers): auto answers are allowed" in text
    run, _ = read_back(serial, want=1)
    assert run.test_phase == "production"


@pytest.mark.parametrize(
    ("phase", "source", "refused"),
    [
        ("production", "agent", True),
        ("production", "agent_relayed", False),
        ("development", "agent", False),
    ],
)
def test_a_value_an_agent_chose_stops_a_run_that_needs_the_operators(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
    source: SourceWord,
    refused: bool,
) -> None:
    _project(pytester)
    _write(pytester, "test_rail.py", "def test_x():\n    pass\n")
    monkeypatch.setenv(VALUE_SOURCES_ENV, encode_value_sources({"uut_serial_number": source}))
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, f"--test-phase={phase}", f"--uut-serial-number={serial}")
    text = "\n".join(result.outlines + result.errlines)
    if not refused:
        result.assert_outcomes(passed=1)
        return
    _refused(
        result,
        text,
        "policy 'require_operator_answers' (built in): an agent chose `uut_serial_number`",
        "ask the operator for it",
    )


def test_a_required_input_is_asked_for_in_a_rehearsal(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        conftest=_NO_ANSWER,
        extra="required_inputs:\n  wafer_id:\n    message: Wafer?\n    prompt_type: text\n",
    )
    result, text = _rehearse(pytester, "--uut-serial-number=A1")
    _refused(result, text, "required input 'wafer_id'", "require_inputs")


def test_a_rehearsal_is_judged_as_its_phase_and_saved_as_one(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, "require_characteristics: true;require_calibration: true")
    _write(pytester, "parts/board.yaml", _GAP_PART)
    serial = uuid.uuid4().hex
    result, text = _rehearse(
        pytester, "--station-definition=bench", f"--uut-serial-number={serial}", "-q"
    )
    result.assert_outcomes(failed=2)
    assert "has no limit, and phase 'production'" in text
    assert "'scratch' names no characteristic" in text
    assert "testerkit: Rehearsal of production" in text

    run, steps = read_back(serial, want=2)
    assert (run.test_phase, run.run_rehearsal) == ("production", True)
    assert [s.outcome for s in steps] == ["errored", "failed"]
    [manifest] = [
        json.loads(f.read_text())
        for f in (resolve_data_dir() / "files").glob(f"*/{run.session_id}/run_config*.json")
        if not f.name.endswith(".meta.json")
    ]
    assert manifest["phase"] == {"requested": "production", "phase": "production", "reasons": []}
    [project] = [s for s in manifest["sections"] if s["kind"] == "project"]
    digest = project["content_hash"]
    saved = resolve_data_dir() / "files" / "_sections" / digest[:2] / f"{digest}.json"
    production = json.loads(saved.read_text())["phases"]["production"]
    assert None not in production.values() and production["require_committed_files"] is True


def test_show_marks_a_rehearsal_whatever_files_the_run_holds(pytester: pytest.Pytester) -> None:
    """#197: more than 50 files, and one whose name looks like the config record's."""
    _project(pytester)
    _write(
        pytester,
        "test_rail.py",
        "from testerkit import files\n\n\ndef test_many_files():\n"
        '    files.write("run_config_notes", b"plain text")\n'
        "    for i in range(60):\n"
        '        files.write(f"capture_{i}", b"x")\n',
    )
    serial = uuid.uuid4().hex
    result, text = _rehearse(pytester, f"--uut-serial-number={serial}")
    assert result.ret == 0, text
    run, _ = read_back(serial, want=1)

    shown = CliRunner().invoke(
        main, ["show", str(run.run_id), "--data-dir", str(resolve_data_dir())]
    )
    assert shown.exit_code == 0, shown.output
    assert "Rehearsal of production" in shown.output
    listed = CliRunner().invoke(
        main, ["runs", "--uut-serial-number", serial, "--data-dir", str(resolve_data_dir())]
    )
    assert "Rehearsal of production" in listed.output, listed.output


def test_every_site_of_a_rehearsal_is_held_to_the_phase(pytester: pytest.Pytester) -> None:
    _project(pytester)
    _write(pytester, "fixtures/duo.yaml", "name: Duo\nsites:\n  - name: a\n  - name: b\n")
    first, second = uuid.uuid4().hex, uuid.uuid4().hex
    _write(pytester, "test_rail.py", _TESTS + "\ndef test_dmm(dmm):\n    pass\n")
    _, text = _rehearse(
        pytester,
        "--station-definition=bench",
        "--fixture-definition=duo",
        f"--uut-serial-numbers=a={first},b={second}",
    )
    assert "testerkit: Rehearsal of production" in text
    for serial in (first, second):
        run, steps = read_back(serial, want=3)
        assert (run.test_phase, run.run_rehearsal) == ("production", True)
        assert steps[0].outcome == "errored"
        assert "phase 'production'" in (steps[0].message or "")


@pytest.mark.parametrize("fixture", [None, "duo"], ids=["one-site", "two-sites"])
def test_a_rehearsal_checks_calibration_when_it_connects(
    pytester: pytest.Pytester, fixture: str | None
) -> None:
    """Calibration is only known once the instrument answers, so it stops the run there."""
    _project(pytester, "require_calibration: true", cal_due=_PAST)
    _write(pytester, "test_rail.py", "def test_dmm(dmm):\n    pass\n")
    args = ["--station-definition=bench", f"--uut-serial-number={uuid.uuid4().hex}"]
    if fixture:
        _write(pytester, "fixtures/duo.yaml", "name: Duo\nsites:\n  - name: a\n  - name: b\n")
        serials = f"a={uuid.uuid4().hex},b={uuid.uuid4().hex}"
        args = [
            "--station-definition=bench",
            "--fixture-definition=duo",
            f"--uut-serial-numbers={serials}",
        ]
    result, text = _rehearse(pytester, *args)
    assert result.ret != 0, text
    assert "dmm: calibration past due" in text
    assert "set `require_calibration: false` under phases.production" in text
    assert "outcomes.Exit" not in text


@pytest.mark.parametrize("chosen", [True, False], ids=["--fixture-definition", "only-fixture"])
def test_workers_are_refused_with_a_fixture_of_several_sites(
    pytester: pytest.Pytester, chosen: bool
) -> None:
    """Under `-n` the sites ran once per worker, and past the launch check."""
    _project(pytester)
    _write(pytester, "fixtures/duo.yaml", "name: Duo\nsites:\n  - name: a\n  - name: b\n")
    # ``pins`` asks for wiring, so the only fixture there is gets chosen.
    _write(pytester, "test_rail.py", "def test_wired(pins):\n    pass\n")
    args = [
        "--station-definition=bench",
        "-n",
        "2",
        f"--uut-serial-numbers=a={uuid.uuid4().hex},b=B",
    ]
    result = run_pytest(pytester, *args, *(["--fixture-definition=duo"] if chosen else []))
    text = "\n".join(result.outlines + result.errlines)
    _refused(result, text, "fixture 'duo' has several sites", "`-n 2`", "--site")


def test_which_launches_rehearse_and_override(pytester: pytest.Pytester) -> None:
    _project(pytester, extra="", station=False)
    _write(pytester, "test_rail.py", "def test_ok():\n    pass\n")
    _write(pytester, "profiles/prod.yaml", "test_phase: production\nmock_instruments: true\n")

    def run(*args: str) -> tuple[pytest.RunResult, str]:
        result = run_pytest(pytester, "-W", "ignore", *args)
        return result, "\n".join(result.outlines + result.errlines)

    for args, expected in (
        (("--rehearse",), "there is nothing to rehearse"),
        (("--rehearse", "--test-profile=prod", "--test-phase=development"), "give one of them"),
        (("--test-profile=prod",), "mock instruments are on (mock_instruments in profile"),
        (("--test-profile=prod", "--rehearse"), "rehearsal of 'production'"),
    ):
        result, text = run(*args)
        _refused(result, text, expected)

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TESTERKIT_TEST_PHASE", "development")
        result, text = run("--test-profile=prod")
    _refused(result, text, "TESTERKIT_TEST_PHASE 'development' conflicts", "unset TESTERKIT_TEST_")

    result, text = run("--test-profile=prod", "--test-phase=development", "-q")
    result.assert_outcomes(passed=1)
    assert "testerkit: phase 'development'" in text
    result, text = run("--test-profile=prod", "--collect-only")
    assert result.ret == 0, text


def test_a_rehearsal_asks_which_fixture_as_its_phase_does(pytester: pytest.Pytester) -> None:
    """An operator is asked which of two fixtures is on the bench, in development too."""
    _project(pytester, conftest=_COMMITTED)
    for name in ("left", "right"):
        _write(pytester, f"fixtures/{name}.yaml", f"name: {name}\n")
    _write(pytester, "test_rail.py", "def test_x(pins):\n    pass\n")
    result, text = _rehearse(
        pytester, "--station-definition=bench", "--uut-serial-number=A1", crashes=True
    )
    assert "asked: 'Which fixture is on the bench?'" in text, text
    result = run_pytest(pytester, "--station-definition=bench", crashes=True)
    assert "asked: 'Which fixture is on the bench?'" in "\n".join(result.outlines + result.errlines)


# Stands for a repository that does not track drivers/ and assets/.
_UNTRACKED = textwrap.dedent(
    """
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.commit_problems = lambda cwd, loaded: sorted(
        f"{f.parent.name}/{f.name} is not tracked by git"
        for f in loaded
        if f.parent.name in ("bench_drivers", "assets")
    )

    def _fail(config):
        raise AssertionError(f"asked: {config.message!r}")

    set_prompt_handler(_fail)
    """
)


def test_every_loaded_file_is_checked_before_anything_is_asked(pytester: pytest.Pytester) -> None:
    """A driver only the instrument definition names and the calibration records count, and
    the refusal comes before the operator is asked for a required input."""
    _project(
        pytester,
        conftest=_UNTRACKED,
        extra="required_inputs:\n  wafer_id:\n    message: Wafer?\n    prompt_type: text\n",
    )
    _write(pytester, "bench_drivers/__init__.py", "")
    _write(pytester, "bench_drivers/dmm.py", _DRIVERS)
    _write(
        pytester,
        "instruments/acme_m1.yaml",
        "manufacturer: Acme\nmodel: M1\ntype: dmm\ndriver: bench_drivers.dmm.Dmm\n",
    )
    station = pytester.path / "stations" / "bench.yaml"
    station.write_text(station.read_text().replace("    driver: drivers.Dmm\n", ""))

    result, text = _rehearse(pytester, "--station-definition=bench", "--uut-serial-number=A1")

    _refused(
        result,
        text,
        "bench_drivers/__init__.py is not tracked",
        "bench_drivers/dmm.py is not tracked",
        "assets/dmm_sn1.yaml is not tracked",
    )
    assert "asked:" not in text, text


def test_under_ci_a_missing_serial_names_the_flag_and_the_rule(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")
    _project(pytester, conftest=_COMMITTED.partition("def _fail")[0], station=False)

    result, text = _rehearse(pytester)

    _refused(
        result,
        text,
        "--uut-serial-number <serial> or set TESTERKIT_UUT_SERIAL_NUMBER",
        "policy 'require_uut_serial_number' (built in) asks for it",
    )
    assert "USE_AUTO_ANSWERS=1" not in text and "--use-auto-answers" not in text, text


def test_a_near_name_is_suggested_and_the_cli_says_the_phase(pytester: pytest.Pytester) -> None:
    _project(pytester, station=False)
    _write(
        pytester,
        "test_rail.py",
        "import pytest\n\n"
        "@pytest.mark.testerkit_limits(v_rial={'low': 0, 'high': 5})\n"
        "def test_volts(verify):\n    verify('v_rail', 3.3)\n",
    )
    serial = uuid.uuid4().hex

    result = run_pytest(pytester, f"--uut-serial-number={serial}")

    text = "\n".join(result.outlines + result.errlines)
    assert "Did you mean 'v_rial', which has a limit under limits:?" in text, text
    run, _ = read_back(serial, want=1)
    cli = CliRunner()
    shown = cli.invoke(main, ["show", str(run.run_id)])
    assert "Phase: development" in shown.output, shown.output
    listed = cli.invoke(main, ["runs", "--limit", "200"])
    [line] = [line for line in listed.output.splitlines() if serial in line]
    assert "Phase" in listed.output and line.rstrip().endswith("development"), line


def test_an_unlisted_phase_runs_and_says_so_once(pytester: pytest.Pytester) -> None:
    _project(pytester, station=False)
    _write(pytester, "test_rail.py", "def test_ok():\n    pass\n")
    serial = uuid.uuid4().hex

    result = run_pytest(pytester, "--test-phase=prodcution", f"--uut-serial-number={serial}", "-q")

    text = "\n".join(result.outlines + result.errlines)
    result.assert_outcomes(passed=1)
    assert text.count("phase 'prodcution' is not in testerkit.yaml") == 1, text
    assert "did you mean 'production'?" in text, text
    run, _ = read_back(serial, want=1)
    assert run.test_phase == "prodcution"


_BROKEN_TOO = ("--continue-on-collection-errors", "test_rail.py", "test_broken.py")


def test_a_launch_that_goes_on_past_a_collection_error_is_still_checked(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, station=False)
    _write(pytester, "test_broken.py", "import not_a_module\n")

    result, text = _rehearse(pytester, "--uut-serial-number=A1", "--mock-instruments", *_BROKEN_TOO)

    _refused(
        result,
        text,
        "mock instruments are on",
        "steps were left out: test_broken.py (could not be collected)",
    )


def test_a_refused_launch_on_xdist_workers_says_why(pytester: pytest.Pytester) -> None:
    _project(pytester, station=False)

    result, text = _rehearse(pytester, "--uut-serial-number=A1", "--mock-instruments", "-n", "2")

    _refused(result, text, "the run does not start", "mock instruments are on")
    assert "INTERNALERROR" not in text, text


def test_a_serial_of_only_spaces_is_none(pytester: pytest.Pytester) -> None:
    _project(pytester, conftest=_NO_ANSWER, station=False)

    result, text = _rehearse(pytester, "--uut-serial-number=  ")

    _refused(
        result, text, "no unit serial was supplied", "or set `require_uut_serial_number: false`"
    )


def test_every_sites_serial_is_checked_before_any_site_starts(pytester: pytest.Pytester) -> None:
    _project(pytester, station=False)
    sites = "".join(f"  - name: {name}\n" for name in ("a", "b", "c"))
    _write(pytester, "fixtures/trio.yaml", f"name: Trio\nsites:\n{sites}")

    result, text = _rehearse(pytester, "--fixture-definition=trio", "--uut-serial-numbers=a=A9,b= ")

    _refused(result, text, "the serial of site b is empty", "names no serial for site c")
    assert "Traceback" not in text and "INTERNALERROR" not in text, text


def test_use_auto_answers_switched_on_during_a_run_answers_nothing(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")  # nobody can answer, so an unanswered prompt ends at once
    _project(pytester, conftest=_COMMITTED.partition("def _fail")[0], station=False)
    _write(
        pytester,
        "test_rail.py",
        textwrap.dedent(
            """

            from testerkit.models.test_config import PromptConfig
            from testerkit.prompts import ask

            def test_asks(monkeypatch):
                monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
                ask(PromptConfig(message="Ready?", prompt_type="confirm"))
            """
        ),
    )

    result, text = _rehearse(pytester, "--uut-serial-number=A1")

    assert result.ret != 0 and "1 passed" not in text, text
    assert "nothing would answer it" in text, text
