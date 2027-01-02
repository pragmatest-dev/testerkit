"""A run names its mock instruments: at its start, in ``testerkit show``, the report and the
run page (issue 110)."""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from click.testing import CliRunner
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.runs_query import RunsQuery
from testerkit.cli.root import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import InstrumentConnected, RunEnded, RunStarted
from testerkit.data.measurement_text import mock_note, mock_roles
from testerkit.reports.core import generate_report, load_run_data
from tests.polling import wait_until
from tests.test_pytest_plugin.test_run_instruments import (
    _DMM,
    _PSU,
    _project,
    _role,
    _run,
    _run_id,
    _text,
)

pytest_plugins = ["pytester"]

_MAIN = Path(__file__).parents[1] / "test_ui" / "run_page_main.py"


def test_every_instrument_a_mock_is_named_once() -> None:
    used = {"mocked": True, "connected": True}
    records = [{"role": "dmm", **used}, {"role": "psu", **used}]
    # A role that is only declared is not named, and does not make the others "all mocks".
    records.append({"role": "load", "mocked": False, "connected": False})
    mocks, named = mock_roles(records)
    assert mocks == ["dmm", "psu"]
    assert mock_note("dmm", named) == ""


async def test_one_mock_beside_a_real_instrument(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM) + "    mock: true\n", _role(_PSU)],
        """
        def test_rail(dmm, psu, pins, verify):
            verify("rail", 3.3, limit={"low": 3.2, "high": 3.4}, connection=pins["VOUT"])
            verify("rail_in", 5.0, limit={"low": 4.9, "high": 5.1}, connection=pins["VIN"])
        """,
        extra={
            "fixtures/board.yaml": "connections:\n"
            "  vout: {uut_pin: VOUT, instrument_role: dmm}\n"
            "  vin: {uut_pin: VIN, instrument_role: psu}\n"
        },
    )
    result, serial = _run(pytester, "--fixture-definition=board")
    result.assert_outcomes(passed=1)
    assert "testerkit: mock instruments on this station: dmm" in _text(result)
    run_id = str(_run_id(serial))
    data_dir = str(resolve_data_dir())
    # The instrument records are listed once the run is saved, a moment after it ends.
    wait_until(
        lambda: load_run_data(run_id, data_dir).instruments, timeout=30, what="the saved run"
    )

    shown = CliRunner().invoke(main, ["show", run_id])
    assert shown.exit_code == 0, shown.output
    assert "Mock instruments: dmm" in shown.output
    lines = {line.split(":")[0].strip(): line for line in shown.output.splitlines()}
    assert lines["rail"].endswith("(mock: dmm)")
    assert "mock" not in lines["rail_in"]

    report = generate_report(load_run_data(run_id, data_dir), pytester.path, fmt="html")
    html = Path(report).read_text()
    assert "<dt>Mock instruments</dt><dd>dmm</dd>" in html
    assert html.count("(mock: dmm)") == 1

    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run_id}")
        await user.should_see("Mock instruments", retries=50)
        named = user.find(kind=ui.label, content="dmm").elements
        assert [e for e in named if "text-warn" in e.classes]


def test_a_mock_used_through_connect_and_mocked_methods(pytester: pytest.Pytester) -> None:
    """``testerkit.connect()`` inside a test is a use by the run. A mock that is declared and
    never used is not named after the run. ``-q`` keeps the lines at the start."""
    _project(
        pytester,
        [_role(_DMM) + "    mock: true\n", _role(_PSU) + "    mock: true\n"],
        """
        import pytest

        import testerkit

        def test_connect():
            with testerkit.connect("bench") as station:
                station.instrument("dmm")

        @pytest.mark.testerkit_mocks([{"target": "psu.measure_current", "return_value": 1.0}])
        def test_methods():
            pass
        """,
    )
    result, serial = _run(pytester, "-q", "-k", "connect")
    result.assert_outcomes(passed=1, deselected=1)
    assert "testerkit: mock instruments on this station: dmm, psu" in _text(result)
    run_id = str(_run_id(serial))
    data_dir = str(resolve_data_dir())
    wait_until(
        lambda: load_run_data(run_id, data_dir).instruments, timeout=30, what="the saved run"
    )
    assert load_run_data(run_id, data_dir).mock_roles == ["dmm"], load_run_data(
        run_id, data_dir
    ).instruments

    listed, _ = _run(pytester, "--collect-only")
    assert "testerkit: mocked methods in these tests: psu (measure_current)" in _text(listed)


def test_a_mock_stays_one_after_the_real_instrument_is_used(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM)],
        """
        import testerkit

        def test_first():
            with testerkit.connect("m") as station:
                station.instrument("dmm")

        def test_second(instrument):
            instrument("dmm")  # as an argument it would connect before the mock
        """,
        extra={"stations/m.yaml": "instruments:\n" + _role(_DMM) + "    mock: true\n"},
    )
    result, serial = _run(pytester)
    result.assert_outcomes(passed=2)
    assert (pytester.path / "connected_dmm.txt").exists(), "the real one was used"
    run_id = str(_run_id(serial))
    data_dir = str(resolve_data_dir())
    wait_until(
        lambda: load_run_data(run_id, data_dir).instruments, timeout=30, what="the saved run"
    )
    (dmm,) = load_run_data(run_id, data_dir).instruments
    assert (dmm["mocked"], dmm["model"]) == (True, "M1")


async def test_a_run_that_is_not_saved_names_its_mocks(tmp_path: Path) -> None:
    """A run that is going on or was killed has only its events: ``show``, the report and the
    run page read those, each site its own."""
    session, left, right = uuid4(), uuid4(), uuid4()
    store = EventStore()
    try:
        for site, run_id in enumerate((left, right)):
            store.emit(RunStarted(session_id=session, run_id=run_id, site_index=site))
            for connected in (False, True):
                store.emit(
                    InstrumentConnected(
                        session_id=session,
                        run_id=run_id,
                        instrument_role="dmm" if run_id == right else "psu",
                        resource_name="SIM::1",
                        mocked=run_id == right,
                        connected=connected,
                    )
                )
        store.flush()
        data_dir = str(resolve_data_dir())

        def has_instruments(run_id: UUID) -> bool:
            with suppress(FileNotFoundError):  # the index doesn't have the run yet
                return bool(load_run_data(str(run_id), data_dir).instruments)
            return False

        wait_until(
            lambda: all(has_instruments(run_id) for run_id in (left, right)),
            timeout=30,
            what="the events of the run",
        )
        assert load_run_data(str(left), data_dir).mock_roles == []
        assert load_run_data(str(right), data_dir).mock_roles == ["dmm"]

        shown = CliRunner().invoke(main, ["show", str(right)])
        assert "Mock instruments: dmm" in shown.output, shown.output
        report = generate_report(load_run_data(str(right), data_dir), tmp_path, fmt="html")
        assert "<td>dmm (mock)</td>" in Path(report).read_text()

        async with user_simulation(main_file=_MAIN) as user:
            await user.open(f"/results/{left}?site=all")
            await user.should_see("Mock instruments", retries=50)
            named = user.find(kind=ui.label, content=": dmm").elements
            (label,) = [e for e in named if "text-warn" in e.classes]
            assert "psu" not in label.text
    finally:
        for run_id in (left, right):
            store.emit(RunEnded(session_id=session, run_id=run_id, outcome="passed"))
        store.close()


def test_a_run_is_shown_without_its_instruments_when_the_events_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unreadable(*_: object, **__: object) -> None:
        raise RuntimeError("the events service does not answer")

    monkeypatch.setattr(EventStore, "events", unreadable)
    with RunsQuery() as runs:
        assert runs.instruments(str(uuid4())) == []
