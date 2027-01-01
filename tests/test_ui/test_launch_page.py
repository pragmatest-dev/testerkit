"""The launch form: part required, serial optional, station pre-filled, profile-fixed sequence,
mock box starting where the run would (B7-4/5/6, Y203, Y218 (17), (18))."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from testerkit.api.models import LaunchRequest
from testerkit.api.responses import RunLaunchResponse
from testerkit.api.runner import TestRunner

_MAIN = Path(__file__).parent / "launch_page_main.py"


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[LaunchRequest]:
    calls: list[LaunchRequest] = []

    async def fake_start(
        self: TestRunner, request: LaunchRequest, project_root: Path
    ) -> RunLaunchResponse:
        calls.append(request)
        return RunLaunchResponse(run_id="run-1", status="running")

    monkeypatch.setattr(TestRunner, "start", fake_start)
    return calls


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "parts/p1.yaml", "name: P1\npart_number: PN1\n")
    _write(
        tmp_path,
        "stations/bench.yaml",
        "name: Bench\ninstruments:\n  dmm: {type: dmm, resource_name: X, mock: true}\n",
    )
    return tmp_path


async def _until(condition: Callable[[], bool], timeout: float = 10.0) -> None:
    """Wait until *condition* holds; fail with a timeout rather than sleep a fixed time."""
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)


def _select_offering(user: Any, option: str) -> ui.select:
    """The select whose options include *option* (the form has several selects)."""
    return next(s for s in user.find(ui.select).elements if option in s.options)


def _mock_box(user: Any) -> ui.checkbox:
    return next(iter(user.find(ui.checkbox).elements))


async def test_two_parts_and_none_chosen_does_not_start(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(project, "parts/p2.yaml", "name: P2\npart_number: PN2\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        user.find(content="Start Test").click()
        await user.should_see("Pick a part", retries=50)
    assert started == []


async def test_the_only_part_is_pre_selected_and_no_serial_is_sent(
    project: Path, started: list[LaunchRequest]
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        assert _select_offering(user, "p1").value == "p1"
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert len(started) == 1
    assert started[0].uut_serial_number is None
    assert started[0].uut_part_number == "PN1"


async def test_the_station_the_run_would_choose_is_pre_filled(project: Path) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        assert _select_offering(user, "bench").value == "bench"
        assert dict(_select_offering(user, "bench").options)["bench"] == "Bench (only station)"


async def test_a_profile_naming_a_sequence_fixes_the_sequence_field(project: Path) -> None:
    _write(project, "sequences/buck.yaml", "steps:\n  - {name: a, test: tests/t.py::t}\n")
    _write(project, "sequences/other.yaml", "steps:\n  - {name: a, test: tests/t.py::t}\n")
    _write(project, "profiles/p.yaml", "sequence: buck\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?test_profile=p")
        sequence = _select_offering(user, "buck")
        assert sequence.value == "buck"
        assert set(sequence.options) == {"buck"}
        assert not sequence.enabled


@pytest.mark.parametrize(
    ("query", "project_mock", "expected"),
    [
        ("?mock=0", True, False),
        ("?mock=false", True, False),
        ("?mock=true", False, True),
        ("?mock=1", False, True),
        ("", True, True),
        ("", False, False),
    ],
)
async def test_the_mock_box_starts_at_the_url_choice_else_what_the_run_would_use(
    project: Path, query: str, project_mock: bool, expected: bool
) -> None:
    _write(
        project, "testerkit.yaml", f"name: demo\nmock_instruments: {str(project_mock).lower()}\n"
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/launch{query}")
        assert _mock_box(user).value is expected


async def test_the_mock_box_recomputes_when_the_profile_changes(project: Path) -> None:
    _write(project, "profiles/mocked.yaml", "mock_instruments: true\n")
    _write(project, "profiles/real.yaml", "mock_instruments: false\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        box = _mock_box(user)
        profile = _select_offering(user, "mocked")
        assert box.value is False
        profile.set_value("mocked")
        await _until(lambda: box.value is True)
        profile.set_value("real")
        await _until(lambda: box.value is False)


async def test_an_explicit_mock_choice_stops_the_box_following_the_profile(project: Path) -> None:
    _write(project, "profiles/mocked.yaml", "mock_instruments: true\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?mock=0")
        box = _mock_box(user)
        _select_offering(user, "mocked").set_value("mocked")
        await asyncio.sleep(0.2)
        assert box.value is False


async def test_a_station_is_required_only_when_the_run_cannot_choose_one(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(
        project,
        "stations/bench2.yaml",
        "name: Bench 2\ninstruments:\n  dmm: {type: dmm, resource_name: Y, mock: true}\n",
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        assert _select_offering(user, "bench").value in (None, "")
        user.find(content="Start Test").click()
        await user.should_see("Please fill in required fields", retries=50)
        assert started == []
        _select_offering(user, "bench").set_value("bench")
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert started[0].station_definition == "bench"


async def test_a_definition_that_stops_loading_while_the_page_is_open_shows_the_error_card(
    project: Path,
) -> None:
    _write(project, "profiles/p.yaml", "mock_instruments: true\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        profile = _select_offering(user, "p")
        _write(project, "testerkit.yaml", "name: demo\nmock_instruments: [not, a, bool]\n")
        profile.set_value("p")
        await user.should_see("This definition file did not load", retries=50)


async def test_a_part_link_naming_no_part_file_leaves_part_empty_with_a_notice(
    project: Path, started: list[LaunchRequest]
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?part=nope")
        assert _select_offering(user, "p1").value in (None, "")
        await user.should_see("from the link has no part file")
        user.find(content="Start Test").click()
        await user.should_see("Pick a part", retries=50)
    assert started == []


async def test_a_bound_profile_replaces_another_sequence_and_clearing_it_unlocks(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(project, "sequences/buck.yaml", "steps:\n  - {name: a, test: tests/t.py::t}\n")
    _write(project, "sequences/other.yaml", "steps:\n  - {name: a, test: tests/t.py::t}\n")
    _write(project, "profiles/p.yaml", "sequence: buck\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        sequence = _select_offering(user, "other")
        profile = _select_offering(user, "p")
        sequence.set_value("other")
        profile.set_value("p")
        await _until(lambda: not sequence.enabled and sequence.value == "buck")
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
        profile.set_value("")
        await _until(lambda: sequence.enabled)
    assert started[0].sequence == "buck"
    assert started[0].test_profile == "p"


async def test_a_profile_with_steps_and_no_sequence_clears_and_locks_sequence(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(project, "sequences/buck.yaml", "steps:\n  - {name: a, test: tests/t.py::t}\n")
    _write(
        project,
        "profiles/loose.yaml",
        "steps:\n  rail:\n    limits:\n      v_rail: {low: 3.2, high: 3.4, unit: V}\n",
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        sequence = _select_offering(user, "buck")
        profile = _select_offering(user, "loose")
        sequence.set_value("buck")
        profile.set_value("loose")
        await _until(lambda: not sequence.enabled and sequence.value in (None, ""))
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
        profile.set_value("")
        await _until(lambda: sequence.enabled)
    assert started[0].sequence is None
    assert started[0].test_profile == "loose"


@pytest.fixture
def scripts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    recorded: list[str] = []
    monkeypatch.setattr(ui, "run_javascript", lambda code, *a, **k: recorded.append(code))
    return recorded


async def test_an_explicit_mock_off_is_written_to_the_url(
    project: Path, scripts: list[str]
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?mock=1")
        box = _mock_box(user)
        box.set_value(False)
        await _until(lambda: any("mock=0" in s for s in scripts))
        box.set_value(True)
        await _until(lambda: "mock=1" in scripts[-1])


@pytest.mark.parametrize(
    ("value", "expected"), [("TRUE", True), ("False", False), ("1", True), ("0", False)]
)
async def test_the_mock_url_value_is_read_in_any_case(
    project: Path, scripts: list[str], value: str, expected: bool
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/launch?mock={value}")
        box = _mock_box(user)
        assert box.value is expected
        box.set_value(not expected)
        await _until(lambda: f"mock={int(not expected)}" in scripts[-1])
        box.set_value(expected)
        await _until(lambda: f"mock={int(expected)}" in scripts[-1])


async def test_a_mock_box_following_the_profile_writes_no_mock(
    project: Path, scripts: list[str]
) -> None:
    _write(
        project,
        "stations/bench2.yaml",
        "name: Bench 2\ninstruments:\n  dmm: {type: dmm, resource_name: Y, mock: true}\n",
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        _select_offering(user, "bench2").set_value("bench2")
        await _until(lambda: any("history.replaceState" in s for s in scripts))
    assert all("mock=" not in s for s in scripts if "history.replaceState" in s)


async def test_a_required_input_is_given_to_the_launch_and_not_asked(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(
        project,
        "testerkit.yaml",
        "name: demo\nrequired_inputs:\n  board_serial:\n    message: Board serial\n"
        "    prompt_type: text\n  line:\n    message: Line\n    prompt_type: choice\n"
        "    choices: [A, B]\n  operator_id:\n    message: Operator\n",
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        await user.should_see("Board serial (optional)", retries=50)
        await user.should_see("Line (optional)")
        # Operator is the form's own Operator field, not a second input.
        labels = [e.text for e in user.find(ui.label).elements]
        assert "Operator (optional)" in labels
        assert "Operator (optional) (optional)" not in labels
        board = next(e for e in user.find(ui.input).elements if not e.props.get("placeholder"))
        board.value = "B-7"
        _select_offering(user, "A").value = "B"
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert started[0].inputs == {"board_serial": "B-7", "line": "B"}


async def test_a_launch_with_no_required_input_values_sends_none(
    project: Path, started: list[LaunchRequest]
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert started[0].inputs is None


_INPUTS = (
    "name: demo\nrequired_inputs:\n  humidity:\n    message: Humidity?\n    prompt_type: number\n"
    "    unit: '%'\n  operator_id:\n    message: Operator\nphases:\n  production:\n"
    "    require_all_steps: false\n"
)


def _start(user: Any) -> ui.button:
    return next(b for b in user.find(ui.button).elements if b.text == "Start Test")


def _humidity(user: Any) -> ui.input:
    return next(e for e in user.find(ui.input).elements if e.props.get("inputmode") == "decimal")


async def test_a_missing_required_input_keeps_start_off(
    project: Path, started: list[LaunchRequest], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("TEST_PHASE", "TEST_PROFILE", "HUMIDITY", "OPERATOR_ID"):
        monkeypatch.delenv(f"TESTERKIT_{name}", raising=False)
    _write(project, "testerkit.yaml", _INPUTS)
    _write(project, "profiles/prod.yaml", "test_phase: production\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?test_profile=prod")
        await user.should_see("Humidity? (required, %)", retries=50)
        await user.should_see("Operator (required)")
        assert not _start(user).enabled
        _humidity(user).value = "40"
        assert not _start(user).enabled
        operator = next(
            e for e in user.find(ui.input).elements if e.props.get("placeholder") == "Your name"
        )
        operator.value = "RF"
        assert _start(user).enabled
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert started[0].inputs == {"humidity": "40"}
    assert started[0].operator_id == "RF"


async def test_a_wrong_required_input_is_refused_in_the_form(
    project: Path, started: list[LaunchRequest], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("TEST_PHASE", "TEST_PROFILE", "HUMIDITY"):
        monkeypatch.delenv(f"TESTERKIT_{name}", raising=False)
    _write(project, "testerkit.yaml", _INPUTS)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        # development requires nothing, so a blank may start; a wrong value may not
        await user.should_see("Humidity? (optional, %)", retries=50)
        assert _start(user).enabled
        _humidity(user).value = "abc"
        await user.should_see("asks for a number")
        assert not _start(user).enabled
        _humidity(user).value = "23.4"
        assert _start(user).enabled
    assert started == []


async def test_a_number_field_keeps_what_was_typed(
    project: Path, started: list[LaunchRequest], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("TEST_PHASE", "TEST_PROFILE", "HUMIDITY"):
        monkeypatch.delenv(f"TESTERKIT_{name}", raising=False)
    _write(project, "testerkit.yaml", _INPUTS)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        await user.should_see("Humidity?", retries=50)
        field = _humidity(user)
        assert field.props.get("type") != "number"  # a browser turns `1,5` there into 15
        for typed in ("1,5", "1e"):
            field.value = typed
            await user.should_see("asks for a number")
            assert field.value == typed and not _start(user).enabled


@pytest.mark.parametrize(
    ("phase", "given", "label", "refused"),
    [("development", "wet", "optional", True), ("production", "40", "required", False)],
)
async def test_a_variable_is_checked_apart_from_what_the_phase_requires(
    project: Path,
    started: list[LaunchRequest],
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
    given: str,
    label: str,
    refused: bool,
) -> None:
    for name in ("TEST_PROFILE", "OPERATOR_ID"):
        monkeypatch.delenv(f"TESTERKIT_{name}", raising=False)
    monkeypatch.setenv("TESTERKIT_TEST_PHASE", phase)
    monkeypatch.setenv("TESTERKIT_HUMIDITY", given)
    monkeypatch.setenv("TESTERKIT_OPERATOR_ID", "RF")
    _write(project, "testerkit.yaml", _INPUTS)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        await user.should_see(f"Humidity? ({label}, %)", retries=50)
        if refused:
            await user.should_see("TESTERKIT_HUMIDITY")
        else:
            await user.should_not_see("TESTERKIT_HUMIDITY")
        assert _start(user).enabled is not refused


async def test_the_default_profile_is_named_and_running_without_one_can_be_chosen(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(project, "testerkit.yaml", "name: demo\ndefault_profile: dev\n")
    _write(project, "profiles/dev.yaml", "mock_instruments: true\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        profile = _select_offering(user, "dev")
        assert (profile.value, profile.options) == ("dev", {"": "(none)", "dev": "dev (default)"})
        assert _mock_box(user).value is True
        user.find(content="Start Test").click()
        await _until(lambda: len(started) == 1)

        profile.set_value("")
        await _until(lambda: _mock_box(user).value is False)
        user.find(content="Start Test").click()
        await _until(lambda: len(started) == 2)

    sent = [(r.test_profile, r.no_test_profile) for r in started]
    assert sent == [(None, False), (None, True)]


async def test_a_profile_variable_is_named_and_can_be_switched_off(
    project: Path, started: list[LaunchRequest], monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(project, "profiles/cold.yaml", "mock_instruments: true\n")
    monkeypatch.setenv("TESTERKIT_TEST_PROFILE", "cold")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        profile = _select_offering(user, "cold")
        assert profile.options == {"": "(none)", "cold": "cold (TESTERKIT_TEST_PROFILE)"}
        assert profile.value == "cold"
        assert _mock_box(user).value is True
        profile.set_value("")
        await _until(lambda: _mock_box(user).value is False)
        user.find(content="Start Test").click()
        await _until(lambda: len(started) == 1)
        assert started[0].no_test_profile and started[0].test_profile is None

        await user.open("/launch?test_profile=")
        assert _select_offering(user, "cold").value == ""


_SITES = (
    "name: Two\nsites:\n  - {name: left, connections: {}}\n  - {name: right, connections: {}}\n"
)


@pytest.mark.parametrize("named", [True, False])
async def test_a_fixture_with_several_sites_takes_a_serial_number_for_each(
    project: Path, started: list[LaunchRequest], named: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Named by ``default_fixture``, or the only fixture that fits."""
    focused: list[str] = []

    def run_method(field: ui.input, name: str, *_: Any) -> None:
        if name == "focus":
            focused.append(field.props["label"])

    monkeypatch.setattr(ui.input, "run_method", run_method)
    _write(project, "fixtures/two.yaml", _SITES)
    if named:
        _write(project, "testerkit.yaml", "name: demo\ndefault_fixture: two\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        await user.should_see("UUT Serial Numbers (optional)")
        fields = {e.props["label"]: e for e in user.find(ui.input).elements if "label" in e.props}
        fields["left"].set_value("SN1")
        user.find(content="Start Test").click()
        await user.should_see("Give a serial number for every site, or for none", retries=50)
        UserInteraction(user, {fields["left"]}, None).trigger("keydown.enter")
        await _until(lambda: focused == ["right"])
        fields["right"].set_value("SN1")
        assert fields["right"].error == "Same serial number as site left"
        user.find(content="Start Test").click()
        await asyncio.sleep(0.5)  # time for the click to be handled
        assert not started
        fields["right"].set_value("SN2")
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert started[0].uut_serial_numbers == {"left": "SN1", "right": "SN2"}
    assert started[0].uut_serial_number is None


async def test_the_test_of_a_tests_page_is_filled_in_and_sent(
    project: Path, started: list[LaunchRequest]
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?test=tests/test_rail.py")
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert started[0].test_path == "tests/test_rail.py"
