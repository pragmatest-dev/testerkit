"""Identity inputs resolve once at session start (Y32, Y61, Y124, Y177).

The unit's own driver is connected first; a serial it reports needs no prompt and a serial
given as well must match. Otherwise a phase that requires ``require_uut_serial_number`` asks
(flag, then environment, then a prompt); a serial is asked only where a policy requires it.
"""

from __future__ import annotations

import textwrap
import uuid
from types import SimpleNamespace

import pyarrow.parquet as pq
import pytest

from testerkit.config_errors import ConfigError
from testerkit.data.backends._row_helpers import decode_io_structs
from testerkit.execution._state import SessionInput, set_session_inputs
from testerkit.execution.identity import (
    ReportedIdentity,
    check_reported_part,
    connect_fixture_driver,
    read_fixture_reported_serial,
    read_reported_identity,
    resolve_fixture_serial,
    resolve_serial,
)
from testerkit.execution.phase_policy import PolicyInForce
from testerkit.execution.site_runner import _resolved_flags
from testerkit.models.test_config import FixtureDefinition
from testerkit.pytest_plugin.helpers import given_fixture_serial
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI, read_back

pytest_plugins = ["pytester"]

_REQUIRED = PolicyInForce(name="require_uut_serial_number")


@pytest.fixture(autouse=True)
def _operator_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite runs with auto-confirm on; these runs have an operator (it would demote
    every run to ``development``)."""
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)


@pytest.fixture
def serial(monkeypatch: pytest.MonkeyPatch) -> str:
    """A serial no earlier run recorded: the unit reports it, or the operator types it."""
    value = f"SN-{uuid.uuid4().hex[:12]}"
    monkeypatch.setenv("UNIT_SN", value)
    return value


def _no_prompt() -> str | None:
    raise AssertionError("must not prompt")


class TestResolveSerial:
    def test_reported_needs_no_prompt(self) -> None:
        choice = resolve_serial(given=None, reported="R1", required=_REQUIRED, prompt=_no_prompt)
        assert (choice.serial, choice.source) == ("R1", "reported")

    def test_given_and_reported_must_match(self) -> None:
        with pytest.raises(ConfigError, match="reports serial 'R1'.*gave 'X9'"):
            resolve_serial(given="X9", reported="R1", required=None, prompt=_no_prompt)
        choice = resolve_serial(given="R1", reported="R1", required=None, prompt=_no_prompt)
        assert choice.source == "reported"

    def test_given_keeps_its_source_and_is_not_asked(self) -> None:
        choice = resolve_serial(given="S1", reported=None, required=_REQUIRED, prompt=_no_prompt)
        assert (choice.serial, choice.source) == ("S1", "operator")
        choice = resolve_serial(
            given="S1", given_source="config", reported=None, required=None, prompt=_no_prompt
        )
        assert choice.source == "config"

    def test_not_required_and_unknown_is_unknown(self) -> None:
        choice = resolve_serial(given=None, reported=None, required=None, prompt=_no_prompt)
        assert choice.serial is None and choice.source is None

    def test_required_and_unknown_asks(self) -> None:
        choice = resolve_serial(
            given=None, reported=None, required=_REQUIRED, prompt=lambda: " S2 "
        )
        assert choice.serial == "S2"

    @pytest.mark.parametrize("word", ["operator", "agent", "agent_relayed"])
    def test_a_prompts_answer_is_its_answerers(
        self, monkeypatch: pytest.MonkeyPatch, word: str
    ) -> None:
        monkeypatch.setattr("testerkit.execution.identity.answered_by", lambda: word)
        choice = resolve_serial(given=None, reported=None, required=_REQUIRED, prompt=lambda: "S3")
        assert choice.source == word

    @pytest.mark.parametrize("answer", [None, "", "  "])
    def test_required_and_still_unknown_stops_naming_requirement_flag_and_env(
        self, answer: str | None
    ) -> None:
        required = PolicyInForce(name="require_uut_serial_number")
        with pytest.raises(ConfigError) as caught:
            resolve_serial(given=None, reported=None, required=required, prompt=lambda: answer)
        text = str(caught.value)
        assert "policy 'require_uut_serial_number' (built in)" in text
        assert "--uut-serial-number" in text and "TESTERKIT_UUT_SERIAL_NUMBER" in text


class TestFixtureSerial:
    def test_asked_only_when_serialized_and_required(self) -> None:
        required = PolicyInForce(name="require_fixture_serial_number")
        assert (
            resolve_fixture_serial(
                given=None, required=required, serialized=True, prompt=lambda: "F1"
            )
            == "F1"
        )
        for serialized, req in ((False, required), (True, None)):
            assert (
                resolve_fixture_serial(
                    given=None, required=req, serialized=serialized, prompt=_no_prompt
                )
                is None
            )

    def test_given_is_kept(self) -> None:
        assert (
            resolve_fixture_serial(given="F9", required=None, serialized=True, prompt=_no_prompt)
            == "F9"
        )

    def test_required_and_unknown_stops(self) -> None:
        required = PolicyInForce(name="require_fixture_serial_number")
        with pytest.raises(ConfigError, match="require_fixture_serial_number"):
            resolve_fixture_serial(
                given=None, required=required, serialized=True, prompt=lambda: ""
            )


class TestReportedIdentity:
    def test_only_non_empty_strings_count(self) -> None:
        class Driver:
            serial_number = "S1"
            part_number = ""
            revision = 3

        assert read_reported_identity(Driver()) == ReportedIdentity(serial_number="S1")

    def test_part_number_must_agree_with_flag_and_file(self) -> None:
        reported = ReportedIdentity(part_number="pn-1")
        check_reported_part(
            reported, given_part_number="PN-1", part_number="PN-1", part_revision=None, driver="d"
        )
        with pytest.raises(ConfigError, match="reports part number 'pn-1'.*PN-2"):
            check_reported_part(
                reported,
                given_part_number=None,
                part_number="PN-2",
                part_revision=None,
                driver="d",
            )

    def test_revision_must_agree_with_the_part_file(self) -> None:
        with pytest.raises(ConfigError, match="reports revision 'B'.*'A'"):
            check_reported_part(
                ReportedIdentity(revision="B"),
                given_part_number=None,
                part_number=None,
                part_revision="A",
                driver="d",
            )

    def test_revision_must_agree_with_the_flag_when_the_part_file_has_none(self) -> None:
        with pytest.raises(ConfigError, match="reports revision 'B'.*--uut-revision.*'A'"):
            check_reported_part(
                ReportedIdentity(revision="B"),
                given_part_number=None,
                given_revision="A",
                part_number=None,
                part_revision=None,
                driver="d",
            )


_DRIVER = textwrap.dedent(
    """
    import os
    import pathlib

    class Unit:
        serial_number = os.environ.get("UNIT_SN")
        part_number = "WIDGET-1"
        revision = "A"

        def __init__(self, *args):
            pass

        def connect(self):
            with pathlib.Path("connects.txt").open("a") as handle:
                handle.write("connect\\n")

        def disconnect(self):
            with pathlib.Path("connects.txt").open("a") as handle:
                handle.write("disconnect\\n")

    class Silent(Unit):
        serial_number = None
        part_number = None
        revision = None
    """
)

_PROMPT_CONFTEST = textwrap.dedent(
    """
    import os
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.commit_problems = lambda *a, **k: []

    def _answer(config):
        if "Serial number" in config.message:
            return os.environ["UNIT_SN"]
        raise AssertionError(f"unexpected prompt {config.message!r}")

    set_prompt_handler(_answer)
    """
)

_LOT_PROMPT_CONFTEST = textwrap.dedent(
    """
    import os
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.commit_problems = lambda *a, **k: []

    def _answer(config):
        if "Lot" in config.message:
            return os.environ["UNIT_LOT"]
        raise AssertionError(f"unexpected prompt {config.message!r}")

    set_prompt_handler(_answer)
    """
)

_LOT_YAML = (
    "name: demo\nphases:\n  development:\n    require_inputs: true\n"
    "required_inputs:\n  uut_lot_number:\n    message: Lot?\n    prompt_type: text\n"
)


_NO_PROMPT_CONFTEST = textwrap.dedent(
    """
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.commit_problems = lambda *a, **k: []

    def _fail(config):
        raise AssertionError(f"must not prompt: {config.message!r}")

    set_prompt_handler(_fail)
    """
)


def _project(
    pytester: pytest.Pytester,
    *,
    driver: str | None = None,
    conftest: str = "",
    yaml: str = "name: demo\n",
    test_src: str = 'def test_x(measure):\n    measure("v", 1.0)\n',
    part_extra: str = "",
) -> None:
    pytester.makeini(INI)
    if "phases:" not in yaml:
        yaml += "phases:\n  production:\n"
    (pytester.path / "testerkit.yaml").write_text(yaml)
    (pytester.path / "conftest.py").write_text(conftest)
    (pytester.path / "unit_driver.py").write_text(_DRIVER)
    if driver is not None:
        (pytester.path / "parts").mkdir()
        (pytester.path / "parts" / "widget.yaml").write_text(
            f"name: Widget\npart_number: WIDGET-1\nrevision: A\ndriver: {driver}\n{part_extra}"
        )
    (pytester.path / "test_x.py").write_text(test_src)


def _run(pytester: pytest.Pytester, *args: str, serial: str | None = None):
    result = run_pytest(pytester, "-v", *args)
    return result, (read_back(serial, want=1) if serial else None)


def test_development_asks_a_required_input_its_requirement_names(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    lot = f"LOT-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("UNIT_LOT", lot)
    others = (
        "  room_temperature: {message: Room, prompt_type: number, unit: degC}\n"
        "  wafer_id: {message: Wafer, prompt_type: text}\n"
    )
    # A folder change before the run opens must not change whose inputs are saved.
    change_folder = "def pytest_collection_finish():\n    os.chdir('elsewhere')\n"
    pytester.mkdir("elsewhere")
    _project(pytester, conftest=_LOT_PROMPT_CONFTEST + change_folder, yaml=_LOT_YAML + others)
    serial = uuid.uuid4().hex
    result, back = _run(
        pytester,
        f"--uut-serial-number={serial}",
        "--room-temperature=23.4",
        "--wafer-id=7",
        serial=serial,
    )
    result.assert_outcomes(passed=1)
    assert back is not None
    run, rows = back
    assert run.uut_lot_number == lot
    # The other answers were asked for, required, and then lost. They are the run's own inputs,
    # and no step's: a reading is compared only with readings that have the same step inputs.
    (file_path,) = {r.file_path for r in rows}
    records = pq.read_table(file_path).to_pylist()
    (run_row,) = [r for r in records if r["record_type"] == "run"]
    assert decode_io_structs(run_row["inputs"]) == {"room_temperature": 23.4, "wafer_id": "7"}
    kept = {e["name"]: (e["unit"], e["source_method"]) for e in run_row["inputs"]}
    # The suite runs with ``CI`` set, so what a flag gave is the CI job's: ``config``.
    assert kept == {"room_temperature": ("degC", "config"), "wafer_id": (None, "config")}
    assert not any(r["inputs"] for r in records if r["record_type"] != "run")


def test_development_with_required_inputs_asks_no_serial(
    pytester: pytest.Pytester,
) -> None:
    # _NO_PROMPT_CONFTEST fails the run on any prompt, so passing means no serial prompt.
    _project(pytester, conftest=_NO_PROMPT_CONFTEST, yaml=_LOT_YAML)
    result = run_pytest(pytester, "--uut-lot-number=L1")
    result.assert_outcomes(passed=1)


def test_development_with_a_written_requirement_and_no_serial_stops(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester, yaml="name: demo\nphases:\n  development:\n    require_uut_serial_number: true\n"
    )
    result = run_pytest(pytester)
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert "policy 'require_uut_serial_number' (testerkit.yaml:4)" in text
    assert "--uut-serial-number" in text and "TESTERKIT_UUT_SERIAL_NUMBER" in text


def test_environment_serial_satisfies_the_requirement(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(
        pytester, yaml="name: demo\nphases:\n  development:\n    require_uut_serial_number: true\n"
    )
    serial = uuid.uuid4().hex
    monkeypatch.setenv("TESTERKIT_UUT_SERIAL_NUMBER", serial)
    result, back = _run(pytester, serial=serial)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "config"  # the suite runs under CI


def test_the_flag_serial_is_recorded_when_the_environment_also_has_one(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester)
    flag_serial = f"SN-FLAG-{uuid.uuid4().hex}"
    monkeypatch.setenv("TESTERKIT_UUT_SERIAL_NUMBER", f"SN-ENV-{uuid.uuid4().hex}")
    result, back = _run(pytester, f"--uut-serial-number={flag_serial}", serial=flag_serial)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_serial_number == flag_serial


def test_a_missing_serial_is_asked_through_the_prompt_in_a_non_development_phase(
    pytester: pytest.Pytester, serial: str
) -> None:
    _project(pytester, conftest=_PROMPT_CONFTEST)
    result, back = _run(pytester, "--test-phase=production", serial=serial)
    result.assert_outcomes(passed=1)
    assert back is not None
    assert back[0].uut_serial_number == serial
    assert back[0].uut_identity_source == "operator"


def test_development_asks_a_serial_that_a_policy_requires(
    pytester: pytest.Pytester, serial: str
) -> None:
    _project(
        pytester,
        conftest=_PROMPT_CONFTEST,
        yaml="name: demo\nphases:\n  development:\n    require_uut_serial_number: true\n",
    )
    result, back = _run(pytester, serial=serial)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].test_phase == "development"


def test_development_asks_no_serial_unless_a_policy_requires_it(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, conftest=_NO_PROMPT_CONFTEST)
    result = run_pytest(pytester)
    result.assert_outcomes(passed=1)


def test_a_reported_serial_needs_no_prompt_and_is_recorded_reported(
    pytester: pytest.Pytester, serial: str
) -> None:
    _project(pytester, driver="unit_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    result, back = _run(pytester, "--test-phase=production", serial=serial)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "reported"


def test_a_given_serial_that_differs_from_the_reported_one_stops_the_run(
    pytester: pytest.Pytester, serial: str
) -> None:
    _project(pytester, driver="unit_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    result = run_pytest(pytester, "--test-phase=production", "--uut-serial-number=OTHER")
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert f"reports serial '{serial}'" in text and "'OTHER'" in text


def test_a_given_serial_that_matches_the_reported_one_runs(
    pytester: pytest.Pytester, serial: str
) -> None:
    _project(pytester, driver="unit_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    result, back = _run(
        pytester, "--test-phase=production", f"--uut-serial-number={serial}", serial=serial
    )
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "reported"


def test_a_unit_that_reports_nothing_is_asked(pytester: pytest.Pytester, serial: str) -> None:
    _project(pytester, driver="unit_driver.Silent", conftest=_PROMPT_CONFTEST)
    result, back = _run(pytester, "--test-phase=production", serial=serial)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "operator"


def test_under_mock_instruments_the_unit_reports_nothing(pytester: pytest.Pytester) -> None:
    _project(pytester, driver="unit_driver.Unit")
    serial = uuid.uuid4().hex
    result, back = _run(
        pytester, "--mock-instruments", f"--uut-serial-number={serial}", serial=serial
    )
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "config"
    assert not (pytester.path / "connects.txt").exists()  # the mock never touched the driver


def test_a_reported_part_number_that_contradicts_the_part_file_stops_the_run(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, driver="unit_driver.Unit")
    (pytester.path / "parts" / "widget.yaml").write_text(
        "name: Widget\npart_number: OTHER-9\nrevision: A\ndriver: unit_driver.Unit\n"
    )
    result = run_pytest(pytester)
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert "reports part number 'WIDGET-1'" in text and "OTHER-9" in text


def test_the_uut_fixture_yields_the_session_instance_without_a_second_connect(
    pytester: pytest.Pytester, serial: str
) -> None:
    _project(
        pytester,
        driver="unit_driver.Unit",
        test_src=(
            f"def test_a(uut):\n    assert uut.serial_number == '{serial}'\n"
            "def test_b(uut):\n    assert uut is not None\n"
        ),
    )
    result = run_pytest(pytester)
    result.assert_outcomes(passed=2)
    assert (pytester.path / "connects.txt").read_text().splitlines() == ["connect", "disconnect"]


def test_development_neither_asks_nor_warns_about_a_missing_required_input(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        conftest=_NO_PROMPT_CONFTEST,
        yaml=(
            "name: demo\nrequired_inputs:\n  wafer_id:\n    message: Wafer?\n"
            "    prompt_type: text\n"
        ),
    )
    result = run_pytest(pytester, "-W", "default")
    result.assert_outcomes(passed=1)
    assert "required input 'wafer_id'" not in "\n".join(result.errlines)


_GIT_CLEAN_CONFTEST = (
    "import testerkit.execution._git as git\n\ngit.commit_problems = lambda *a, **k: []\n"
)


def test_a_missing_required_input_is_a_usage_error_not_a_traceback(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        conftest=_GIT_CLEAN_CONFTEST,
        yaml=(
            "name: demo\nrequired_inputs:\n  lot:\n    message: Lot?\n"
            "    prompt_type: text\n    timeout_seconds: 2\n"
        ),
    )
    result = run_pytest(pytester, "--test-phase=production")
    text = "\n".join(result.outlines + result.errlines)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "INTERNALERROR" not in text
    assert "required input 'lot' was not supplied" in text and "--lot" in text


def test_a_required_input_missing_headless_stops_naming_flag_env_and_requirement(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        conftest=_GIT_CLEAN_CONFTEST,
        yaml=(
            "name: demo\nphases:\n  production:\n    require_uut_serial_number: false\n"
            "    require_inputs: true\n"
            "required_inputs:\n  wafer_id:\n    message: Wafer?\n    prompt_type: text\n"
            "    timeout_seconds: 2\n"
        ),
    )
    result = run_pytest(pytester, "--test-phase=production")
    text = "\n".join(result.outlines + result.errlines)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "--wafer-id" in text and "TESTERKIT_WAFER_ID" in text
    assert "policy 'require_inputs' (testerkit.yaml:" in text
    assert "1 passed" not in text


def test_a_typed_serial_beats_a_reported_part_number_as_the_identity_source(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, driver="unit_driver.Unit")  # reports a part number, no serial (no UNIT_SN)
    typed = f"TYPED-{uuid.uuid4().hex[:10]}"
    result, back = _run(pytester, f"--uut-serial-number={typed}", serial=typed)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "config"


@pytest.mark.parametrize(
    ("flag", "env", "given"),
    [(" F1 ", "F2", "F1"), ("  ", " F2 ", "F2"), (None, "  ", None), ("", None, None)],
)
def test_a_given_fixture_serial_is_stripped_and_a_blank_one_is_none(
    flag: str | None, env: str | None, given: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TESTERKIT_FIXTURE_SERIAL_NUMBER", raising=False)
    if env is not None:
        monkeypatch.setenv("TESTERKIT_FIXTURE_SERIAL_NUMBER", env)
    assert given_fixture_serial(SimpleNamespace(getoption=lambda name: flag)) == given


class FixtureDriver:
    """A fixture's own driver, as the fixture-serial read sees it."""

    def __init__(self, resource_name: str = "") -> None:
        self.manufacturer = "Acme"
        self.model = "F1"
        self.serial = "FX-7"

    def disconnect(self) -> None:
        FixtureDriver.last_disconnected = True


class TestFixtureReportedSerial:
    _FIXTURE = FixtureDefinition(
        id="jig", driver=f"{__name__}.FixtureDriver", resource_name="R", serialized=True
    )
    _REQUIRED = PolicyInForce(name="require_fixture_serial_number")

    def test_the_driver_is_connected_read_and_left_connected(self) -> None:
        FixtureDriver.last_disconnected = False
        driver = connect_fixture_driver(self._FIXTURE, mocked=False)
        assert read_fixture_reported_serial(driver) == "FX-7"
        assert not FixtureDriver.last_disconnected

    def test_a_mock_connects_nothing(self) -> None:
        assert connect_fixture_driver(self._FIXTURE, mocked=True) is None

    def test_a_fixture_without_a_driver_connects_nothing(self) -> None:
        assert connect_fixture_driver(FixtureDefinition(id="plain"), mocked=False) is None

    def test_a_reported_serial_needs_no_prompt(self) -> None:
        serial = resolve_fixture_serial(
            given=None,
            reported="FX-7",
            required=self._REQUIRED,
            serialized=True,
            prompt=_no_prompt,
        )
        assert serial == "FX-7"

    def test_a_given_serial_must_match_the_reported_one(self) -> None:
        with pytest.raises(ConfigError, match="reports serial 'FX-7'.*gave 'FX-8'"):
            resolve_fixture_serial(
                given="FX-8",
                reported="FX-7",
                required=self._REQUIRED,
                serialized=True,
                prompt=_no_prompt,
            )

    def test_nothing_reported_asks_per_the_phase_policy(self) -> None:
        serial = resolve_fixture_serial(
            given=None,
            reported=None,
            required=self._REQUIRED,
            serialized=True,
            prompt=lambda: "FX-9",
        )
        assert serial == "FX-9"


class TestFlagsPassedToWorkers:
    """A worker cannot prompt, so the orchestrator hands over what it resolved by asking."""

    class _Config:
        def __init__(self, **options: str | None) -> None:
            self._options = options

        def getoption(self, name: str, default=None):
            return self._options.get(name.lstrip("-").replace("-", "_"), default)

    def test_prompted_fixture_serial_part_revision_and_inputs_travel_as_flags(self) -> None:
        set_session_inputs({"lot_number": SessionInput("L7", "operator")})
        try:
            config = self._Config(
                fixture_serial_number="F1", uut_part_number="PN-1", uut_revision="B"
            )
            assert _resolved_flags(config, ["tests/"]) == [
                "--fixture-serial-number=F1",
                "--uut-part-number=PN-1",
                "--uut-revision=B",
                "--lot-number=L7",
            ]
        finally:
            set_session_inputs({})

    def test_a_flag_already_on_the_command_line_is_not_repeated(self) -> None:
        config = self._Config(fixture_serial_number="F1")
        assert _resolved_flags(config, ["--fixture-serial-number=F1"]) == []

    def test_the_operator_the_orchestrator_settled_travels_to_every_worker(self) -> None:
        config = self._Config(operator="ryan")
        assert _resolved_flags(config, ["tests/"]) == ["--operator=ryan"]


_JIG_DRIVER = textwrap.dedent(
    """
    import pathlib

    def _log(word):
        with pathlib.Path("jig.txt").open("a") as handle:
            handle.write(word + "\\n")

    class Jig:
        manufacturer = "Acme"
        model = "J1"
        serial = "JIG-7"

        def __init__(self, resource_name=""):
            _log("construct")

        def disconnect(self):
            _log("disconnect")
    """
)

_JIG_YAML = (
    "name: demo\nphases:\n  production:\n    require_fixture_serial_number: true\n"
    "    require_uut_serial_number: false\n"
)


def _jig_project(pytester: pytest.Pytester, test_src: str, *, serialized: bool = True) -> None:
    _project(pytester, conftest=_NO_PROMPT_CONFTEST, yaml=_JIG_YAML, test_src=test_src)
    (pytester.path / "jig_driver.py").write_text(_JIG_DRIVER)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text("name: Bench\n")
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "jig.yaml").write_text(
        "name: Jig\ndriver: jig_driver.Jig\nresource_name: R1\n"
        f"serialized: {str(serialized).lower()}\n"
    )


def test_an_active_fixture_connects_once_and_the_tests_use_that_connection(
    pytester: pytest.Pytester,
) -> None:
    _jig_project(
        pytester,
        "def test_a(instruments):\n    assert 'jig' in instruments\n"
        "def test_b(instruments):\n    assert 'jig' in instruments\n",
    )
    result = run_pytest(pytester, "--test-phase=production", "--fixture-definition=jig")
    result.assert_outcomes(passed=2)
    assert (pytester.path / "jig.txt").read_text().splitlines() == ["construct", "disconnect"]


def test_an_active_fixture_is_disconnected_when_the_session_start_stops(
    pytester: pytest.Pytester,
) -> None:
    _jig_project(pytester, "def test_a():\n    pass\n")
    result = run_pytest(
        pytester,
        "--test-phase=production",
        "--fixture-definition=jig",
        "--fixture-serial-number=OTHER",
    )
    assert result.ret != 0
    assert (pytester.path / "jig.txt").read_text().splitlines() == ["construct", "disconnect"]


def test_an_active_fixture_nobody_asked_for_a_serial_still_connects_once(
    pytester: pytest.Pytester,
) -> None:
    _jig_project(pytester, "def test_a(instruments):\n    assert 'jig' in instruments\n")
    result = run_pytest(pytester, "--fixture-definition=jig")  # development: no serial required
    result.assert_outcomes(passed=1)
    assert (pytester.path / "jig.txt").read_text().splitlines() == ["construct", "disconnect"]


_RESOURCE_DRIVER = textwrap.dedent(
    """
    import pathlib

    class Unit:
        serial_number = None
        part_number = None
        revision = None

        def __init__(self, resource_name=None):
            with pathlib.Path("resource.txt").open("a") as handle:
                handle.write(f"{resource_name}\\n")
    """
)


def test_a_site_connects_its_unit_through_its_own_uut_resource_name(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, driver="resource_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    (pytester.path / "resource_driver.py").write_text(_RESOURCE_DRIVER)
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "duo.yaml").write_text(
        "name: Duo\nsites:\n  - name: a\n    uut_resource_name: COM3\n"
        "  - name: b\n    uut_resource_name: COM4\nuut_resource_name: COM1\n"
    )
    result = run_pytest(pytester, "--fixture-definition=duo", "--site=b", "-W", "ignore")
    result.assert_outcomes(passed=1)
    assert (pytester.path / "resource.txt").read_text().splitlines() == ["COM4"]


def test_a_given_fixture_serial_is_checked_against_a_reported_one_in_any_phase(
    pytester: pytest.Pytester,
) -> None:
    _jig_project(pytester, "def test_a():\n    pass\n", serialized=False)
    result = run_pytest(pytester, "--fixture-definition=jig", "--fixture-serial-number=FX-B")
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert "JIG-7" in text and "FX-B" in text


def _operator_of(pytester: pytest.Pytester, *args: str, yaml: str = "name: demo\n") -> str | None:
    _project(pytester, conftest=_PROMPT_CONFTEST, yaml=yaml)
    serial = f"SN-{uuid.uuid4().hex[:12]}"
    result = run_pytest(pytester, f"--uut-serial-number={serial}", *args)
    result.assert_outcomes(passed=1)
    return read_back(serial, want=1)[0].operator_id


_OPERATOR_INPUT = "name: demo\nrequired_inputs:\n  operator_id:\n    message: Who?\n"
_OPERATOR_INPUT += "    prompt_type: text\n"


def test_the_operator_defaults_to_the_os_login_user(pytester: pytest.Pytester) -> None:
    import getpass

    assert _operator_of(pytester) == getpass.getuser()


def test_the_operator_flag_beats_the_login_user(pytester: pytest.Pytester) -> None:
    assert _operator_of(pytester, "--operator=badge-1") == "badge-1"


def test_a_required_operator_id_is_recorded_as_the_operator(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_OPERATOR_ID", "badge-2")
    assert _operator_of(pytester, yaml=_OPERATOR_INPUT) == "badge-2"


def test_the_operator_flag_beats_a_required_operator_id(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_OPERATOR_ID", "badge-2")
    assert _operator_of(pytester, "--operator=badge-3", yaml=_OPERATOR_INPUT) == "badge-3"


def test_a_required_lot_number_is_recorded_on_the_run(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        conftest=_PROMPT_CONFTEST,
        yaml="name: demo\nrequired_inputs:\n  uut_lot_number:\n    message: Lot?\n"
        "    prompt_type: text\n",
    )
    serial = f"SN-{uuid.uuid4().hex[:12]}"
    result = run_pytest(pytester, f"--uut-serial-number={serial}", "--uut-lot-number=LOT-5")
    result.assert_outcomes(passed=1)
    assert read_back(serial, want=1)[0].uut_lot_number == "LOT-5"


_SITE_CONFTEST = textwrap.dedent(
    """
    import json
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.commit_problems = lambda *a, **k: []
    asked = []

    def _answer(config):
        asked.append(config.message)
        if "Fixture serial" in config.message:
            return FIXTURE_SN
        label = config.message.rsplit(" ", 1)[-1]
        return SERIALS[label]

    set_prompt_handler(_answer)
    """
)

_DUO = "name: Duo\nsites:\n  - name: a\n  - name: b\n"


def test_each_site_of_a_multi_site_fixture_is_asked_for_its_own_serial(
    pytester: pytest.Pytester,
) -> None:
    first, second = f"SN-A-{uuid.uuid4().hex[:10]}", f"SN-B-{uuid.uuid4().hex[:10]}"
    _project(
        pytester,
        conftest=f"SERIALS = {{'a': {first!r}, 'b': {second!r}}}\nFIXTURE_SN = None\n"
        + _SITE_CONFTEST,
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "duo.yaml").write_text(_DUO)
    result = run_pytest(pytester, "--test-phase=production", "--fixture-definition=duo")
    assert result.ret == 0, "\n".join(result.outlines + result.errlines)
    for serial in (first, second):
        assert read_back(serial, want=1)[0].uut_serial_number == serial


def test_each_site_saves_who_answered_its_serial_prompt(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    # In a CI job a serial that a site only got as a variable would read ``config``.
    monkeypatch.setenv("CI", "1")
    first, second = f"SN-A-{uuid.uuid4().hex[:10]}", f"SN-B-{uuid.uuid4().hex[:10]}"
    # An agent passes on the answer for site b; a person answers for site a.
    agent_at_b = textwrap.dedent(
        """
        from testerkit.prompts import core

        def _answer_as(config):
            if config.message.endswith(" b"):
                core._answered_by_var.set("agent_relayed")
            return _answer(config)

        set_prompt_handler(_answer_as)
        """
    )
    _project(
        pytester,
        conftest=f"SERIALS = {{'a': {first!r}, 'b': {second!r}}}\nFIXTURE_SN = None\n"
        + _SITE_CONFTEST
        + agent_at_b,
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "duo.yaml").write_text(_DUO)
    result = run_pytest(pytester, "--test-phase=production", "--fixture-definition=duo")
    assert result.ret == 0, "\n".join(result.outlines + result.errlines)
    assert read_back(first, want=1)[0].uut_identity_source == "operator"
    assert read_back(second, want=1)[0].uut_identity_source == "agent_relayed"


def test_a_serialized_fixture_is_asked_for_its_serial_and_it_is_recorded(
    pytester: pytest.Pytester,
) -> None:
    fixture_serial = f"FX-{uuid.uuid4().hex[:10]}"
    unit_serial = f"SN-{uuid.uuid4().hex[:10]}"
    _project(
        pytester,
        conftest=f"SERIALS = {{}}\nFIXTURE_SN = {fixture_serial!r}\n" + _SITE_CONFTEST,
        yaml=_JIG_YAML,
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "clip.yaml").write_text("name: Clip\nserialized: true\n")
    result = run_pytest(
        pytester,
        "--test-phase=production",
        "--fixture-definition=clip",
        f"--uut-serial-number={unit_serial}",
    )
    result.assert_outcomes(passed=1)
    assert read_back(unit_serial, want=1)[0].fixture_serial_number == fixture_serial


def test_a_workers_typed_serial_that_differs_from_its_units_stops_that_site(
    pytester: pytest.Pytester, serial: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, driver="unit_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "duo.yaml").write_text(_DUO)
    monkeypatch.setenv("_TESTERKIT_SITE_INDEX", "1")
    monkeypatch.setenv("_TESTERKIT_SITE_COUNT", "2")
    monkeypatch.setenv("_TESTERKIT_MOCK_INSTRUMENTS", "0")  # as the orchestrator passes it
    monkeypatch.setenv("TESTERKIT_UUT_SERIAL_NUMBER", f"TYPED-{uuid.uuid4().hex[:8]}")
    result = run_pytest(pytester, "--fixture-definition=duo", "--test-phase=production")
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert f"reports serial '{serial}'" in text and "TYPED-" in text
