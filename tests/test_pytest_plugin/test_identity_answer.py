"""Outside development an instrument that does not say who it is stops the start (Y239).

In-process pytester runs writing to the project data dir; each is found again by a unique
``--uut-serial``.
"""

from __future__ import annotations

import textwrap
import uuid
from uuid import UUID

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.data.event_store import EventStore
from tests.polling import wait_until
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

_DRIVERS = textwrap.dedent(
    """
    from pathlib import Path


    class VisaIOError(Exception):
        \"\"\"Like pyvisa's: not an OSError or a RuntimeError.\"\"\"


    class Psu:
        manufacturer = "Acme"
        model = "P1"
        serial = "SN-2"

        def __init__(self, resource_name=""):
            pass

        def disconnect(self):
            Path("disconnected_psu.txt").write_text("yes")


    class TimesOut:
        def __init__(self, resource_name=""):
            pass

        def query(self, command):
            raise TimeoutError("timed out")


    class VisaTimesOut(TimesOut):
        def query(self, command):
            raise VisaIOError("VI_ERROR_TMO")


    class Stuck(VisaTimesOut):
        # Answers nothing, its disconnect included.

        def disconnect(self):
            raise VisaIOError("VI_ERROR_CONN_LOST")


    class BadCalDate:
        def __init__(self, resource_name=""):
            pass

        @property
        def cal_due(self):
            raise VisaIOError("VI_ERROR_TMO")


    class NoIdentity:
        def __init__(self, resource_name=""):
            pass
    """
)

_PROJECT = textwrap.dedent(
    """
    name: demo
    phases:
      production:
        files_committed: false
        required_inputs_recorded: false
    """
)


def _role(name: str, driver: str, pin: str = "") -> str:
    return (
        f"  {name}:\n    type: dmm\n    driver: drivers.{driver}\n"
        f"    resource_name: ADDR-{name}\n    serial_number: {pin or 'PIN-' + name}\n"
    )


def _project(pytester: pytest.Pytester, roles: str, tests: str) -> None:
    pytester.makeini(
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    (pytester.path / "drivers.py").write_text(_DRIVERS)
    (pytester.path / "testerkit.yaml").write_text(_PROJECT)
    (pytester.path / "stations").mkdir(exist_ok=True)
    (pytester.path / "stations" / "bench.yaml").write_text("instruments:\n" + roles)
    (pytester.path / "test_x.py").write_text(textwrap.dedent(tests))


@pytest.fixture(autouse=True)
def _nobody_auto_confirms(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite auto-confirms prompts; production does not start that way."""
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)


def _run(pytester: pytest.Pytester, *args: str) -> tuple[pytest.RunResult, str, str]:
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, "--station=bench", f"--uut-serial={serial}", *args)
    return result, serial, "\n".join(result.outlines + result.errlines)


def test_a_rehearsal_of_production_stops_before_step_1(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        _role("psu", "Psu", pin="SN-2") + _role("vmeter", "TimesOut"),
        """
        from pathlib import Path

        def test_x(psu, vmeter):
            Path("ran.txt").write_text("x")
        """,
    )
    result, serial, text = _run(pytester, "--test-phase=production", "--rehearse")

    assert result.ret == pytest.ExitCode.USAGE_ERROR, text
    assert "vmeter: the instrument at 'ADDR-vmeter' did not answer" in text
    assert "TimeoutError: timed out" in text
    assert "Fix:" in text
    assert not (pytester.path / "ran.txt").exists()
    assert (pytester.path / "disconnected_psu.txt").exists()


def test_a_lookup_by_name_that_is_not_answered_stops_the_run(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        _role("vmeter", "TimesOut"),
        """
        from pathlib import Path

        def test_first(instrument):
            instrument("vmeter")

        def test_second():
            Path("ran_second.txt").write_text("x")
        """,
    )
    result, _, text = _run(pytester, "--test-phase=production", "-p", "no:randomly")

    assert result.ret != 0
    assert "did not answer when asked for its identity" in text
    assert not (pytester.path / "ran_second.txt").exists()


def test_an_active_fixture_driver_that_does_not_answer_stops_the_start(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        _role("psu", "Psu", pin="SN-2"),
        """
        from pathlib import Path

        def test_x():
            Path("ran.txt").write_text("x")
        """,
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "jig.yaml").write_text(
        "driver: drivers.TimesOut\nresource_name: ADDR-jig\n"
    )
    result, _, text = _run(pytester, "--test-phase=production", "--fixture=jig")

    assert result.ret == pytest.ExitCode.USAGE_ERROR, text
    assert "jig: the instrument at 'ADDR-jig' did not answer" in text
    assert not (pytester.path / "ran.txt").exists()


def test_development_warns_and_runs_on_the_serial_in_the_file(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        _role("vmeter", "VisaTimesOut") + _role("aux", "NoIdentity"),
        """
        def test_x(vmeter, aux):
            pass
        """,
    )
    result, serial, text = _run(pytester)

    result.assert_outcomes(passed=1, warnings=None)
    assert "did not answer when asked for its identity (VisaIOError: VI_ERROR_TMO)" in text

    def find() -> UUID | None:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, serial=serial, include_incomplete=True)
        return UUID(str(runs[0].run_id)) if runs and runs[0].run_id else None

    events = EventStore.get_shared().events(
        run_id=wait_until(find, timeout=30.0, what=f"a run for serial {serial}"),
        event_type="fixture.instrument_connected",
    )
    sources = {e["role"]: e["identity_source"] for e in events if e["connected"]}
    assert sources == {"vmeter": "config", "aux": "config"}


def _outcome(serial: str) -> str:
    def find() -> str | None:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, serial=serial, include_incomplete=True)
        outcome = runs[0].outcome if runs else None
        return None if outcome in (None, "running") else str(outcome)

    return wait_until(find, timeout=30.0, what=f"the end of the run for serial {serial}")


def test_a_failing_disconnect_keeps_neither_the_others_nor_the_run_from_ending(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        _role("psu", "Psu", pin="SN-2") + _role("vmeter", "Stuck"),
        """
        def test_x(psu, vmeter):
            pass
        """,
    )
    result, serial, text = _run(pytester)

    result.assert_outcomes(passed=1, warnings=None)
    assert "Failed to cleanup instrument 'vmeter' at 'ADDR-vmeter': VisaIOError" in text
    assert (pytester.path / "disconnected_psu.txt").exists()
    assert _outcome(serial) == "done"

    (pytester.path / "disconnected_psu.txt").unlink()
    result, _, text = _run(pytester, "--test-phase=production")

    assert result.ret == pytest.ExitCode.USAGE_ERROR, text
    assert "did not answer when asked for its identity (VisaIOError: VI_ERROR_TMO)" in text
    assert "Expected serial number 'PIN-vmeter'." in text
    assert "could not connect" not in text
    assert (pytester.path / "disconnected_psu.txt").exists()


@pytest.mark.parametrize(
    ("driver", "phase", "message"),
    [
        ("Stuck", "production", "jig: the instrument at 'ADDR-jig' did not answer"),
        ("BadCalDate", "development", "reading `cal_due` from the instrument at 'ADDR-jig'"),
    ],
)
def test_a_broken_fixture_driver_stops_with_its_own_message(
    pytester: pytest.Pytester, driver: str, phase: str, message: str
) -> None:
    _project(pytester, _role("psu", "Psu", pin="SN-2"), "def test_x():\n    pass\n")
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "jig.yaml").write_text(
        f"driver: drivers.{driver}\nresource_name: ADDR-jig\nmodel: J1\n"
    )
    result, _, text = _run(pytester, f"--test-phase={phase}", "--fixture=jig")

    assert result.ret == pytest.ExitCode.USAGE_ERROR, text
    assert message in text
