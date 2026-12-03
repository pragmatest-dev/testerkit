"""Identity inputs resolve once at session start (Y32, Y61, Y124, Y177).

The unit's own driver is connected first; a serial it reports needs no prompt and a serial
given as well must match. Otherwise a phase that requires ``unit_serial_recorded`` asks
(flag, then environment, then a prompt); development never prompts.
"""

from __future__ import annotations

import textwrap
import uuid

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.identity import (
    ReportedIdentity,
    check_reported_part,
    read_reported_identity,
    resolve_fixture_serial,
    resolve_serial,
)
from testerkit.execution.phase_policy import RequirementInForce
from tests.test_execution.test_sequence_run import INI, read_back

pytest_plugins = ["pytester"]

_REQUIRED = RequirementInForce(name="unit_serial_recorded")


@pytest.fixture(autouse=True)
def _operator_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite runs with auto-confirm on; these runs have an operator (it would demote
    every run to ``development``, which never prompts)."""
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)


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

    def test_given_is_entered_and_not_asked(self) -> None:
        choice = resolve_serial(given="S1", reported=None, required=_REQUIRED, prompt=_no_prompt)
        assert (choice.serial, choice.source) == ("S1", "entered")

    def test_not_required_and_unknown_is_unknown(self) -> None:
        choice = resolve_serial(given=None, reported=None, required=None, prompt=_no_prompt)
        assert choice.serial is None and choice.source is None

    def test_required_and_unknown_asks(self) -> None:
        choice = resolve_serial(
            given=None, reported=None, required=_REQUIRED, prompt=lambda: " S2 "
        )
        assert (choice.serial, choice.source) == ("S2", "entered")

    @pytest.mark.parametrize("answer", [None, "", "  ", "UUT001"])
    def test_required_and_still_unknown_stops_naming_requirement_flag_and_env(
        self, answer: str | None
    ) -> None:
        required = RequirementInForce(name="unit_serial_recorded")
        with pytest.raises(ConfigError) as caught:
            resolve_serial(given=None, reported=None, required=required, prompt=lambda: answer)
        text = str(caught.value)
        assert "requirement 'unit_serial_recorded' (built in)" in text
        assert "--uut-serial" in text and "TESTERKIT_UUT_SERIAL" in text


class TestFixtureSerial:
    def test_asked_only_when_serialized_and_required(self) -> None:
        required = RequirementInForce(name="fixture_serial_recorded")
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
        required = RequirementInForce(name="fixture_serial_recorded")
        with pytest.raises(ConfigError, match="fixture_serial_recorded"):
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


_DRIVER = textwrap.dedent(
    """
    import pathlib

    class Unit:
        serial_number = "SN-REPORTED"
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
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.is_git_clean = lambda: True

    def _answer(config):
        if "Serial number" in config.message:
            return "SN-PROMPTED"
        raise AssertionError(f"unexpected prompt {config.message!r}")

    set_prompt_handler(_answer)
    """
)

_NO_PROMPT_CONFTEST = textwrap.dedent(
    """
    import testerkit.execution._git as git
    from testerkit.prompts import set_prompt_handler

    git.is_git_clean = lambda: True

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
    result = pytester.runpytest_subprocess("-v", *args)
    return result, (read_back(serial, want=1) if serial else None)


def test_development_with_a_written_requirement_and_no_serial_stops(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester, yaml="name: demo\nphases:\n  development:\n    require: [unit_serial_recorded]\n"
    )
    result = pytester.runpytest_subprocess()
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert "requirement 'unit_serial_recorded' (testerkit.yaml:4)" in text
    assert "--uut-serial" in text and "TESTERKIT_UUT_SERIAL" in text


def test_environment_serial_satisfies_the_requirement(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(
        pytester, yaml="name: demo\nphases:\n  development:\n    require: [unit_serial_recorded]\n"
    )
    serial = uuid.uuid4().hex
    monkeypatch.setenv("TESTERKIT_UUT_SERIAL", serial)
    result, back = _run(pytester, serial=serial)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "entered"


def test_a_missing_serial_is_asked_through_the_prompt_in_a_non_development_phase(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, conftest=_PROMPT_CONFTEST)
    result, back = _run(pytester, "--test-phase=production", serial="SN-PROMPTED")
    result.assert_outcomes(passed=1)
    assert back is not None
    assert back[0].uut_serial_number == "SN-PROMPTED"
    assert back[0].uut_identity_source == "entered"


def test_development_never_prompts_for_a_serial(pytester: pytest.Pytester) -> None:
    _project(pytester, conftest=_NO_PROMPT_CONFTEST)
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=1)


def test_a_reported_serial_needs_no_prompt_and_is_recorded_reported(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, driver="unit_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    result, back = _run(pytester, "--test-phase=production", serial="SN-REPORTED")
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "reported"


def test_a_given_serial_that_differs_from_the_reported_one_stops_the_run(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, driver="unit_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    result = pytester.runpytest_subprocess("--test-phase=production", "--uut-serial=OTHER")
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert "reports serial 'SN-REPORTED'" in text and "'OTHER'" in text


def test_a_given_serial_that_matches_the_reported_one_runs(pytester: pytest.Pytester) -> None:
    _project(pytester, driver="unit_driver.Unit", conftest=_NO_PROMPT_CONFTEST)
    result, back = _run(
        pytester, "--test-phase=production", "--uut-serial=SN-REPORTED", serial="SN-REPORTED"
    )
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "reported"


def test_a_unit_that_reports_nothing_is_asked(pytester: pytest.Pytester) -> None:
    _project(pytester, driver="unit_driver.Silent", conftest=_PROMPT_CONFTEST)
    result, back = _run(pytester, "--test-phase=production", serial="SN-PROMPTED")
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "entered"


def test_under_mock_instruments_the_unit_reports_nothing(pytester: pytest.Pytester) -> None:
    _project(pytester, driver="unit_driver.Unit")
    serial = uuid.uuid4().hex
    result, back = _run(pytester, "--mock-instruments", f"--uut-serial={serial}", serial=serial)
    result.assert_outcomes(passed=1)
    assert back is not None and back[0].uut_identity_source == "entered"
    assert not (pytester.path / "connects.txt").exists()  # the mock never touched the driver


def test_a_reported_part_number_that_contradicts_the_part_file_stops_the_run(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, driver="unit_driver.Unit")
    (pytester.path / "parts" / "widget.yaml").write_text(
        "name: Widget\npart_number: OTHER-9\nrevision: A\ndriver: unit_driver.Unit\n"
    )
    result = pytester.runpytest_subprocess()
    assert result.ret != 0
    text = "\n".join(result.outlines + result.errlines)
    assert "reports part number 'WIDGET-1'" in text and "OTHER-9" in text


def test_the_uut_fixture_yields_the_session_instance_without_a_second_connect(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        driver="unit_driver.Unit",
        test_src=(
            "def test_a(uut):\n    assert uut.serial_number == 'SN-REPORTED'\n"
            "def test_b(uut):\n    assert uut is not None\n"
        ),
    )
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=2)
    assert (pytester.path / "connects.txt").read_text().splitlines() == ["connect", "disconnect"]


def test_development_warns_about_a_missing_required_input_and_records_it_empty(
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
    result = pytester.runpytest_subprocess("-W", "default")
    result.assert_outcomes(passed=1)
    assert "required input 'wafer_id' was not given" in "\n".join(result.errlines)
