"""The sequence editor's past readings: under a limit and on the History tab.

The query is replaced, so no daemon starts, but for the one test of the real store, which
writes to the project data dir and finds its runs by a sequence id of its own.
"""

from __future__ import annotations

import asyncio
import textwrap
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from testerkit.analysis.measurement_facets import ParametricRow
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import MeasurementCombinationsCatalogRow
from testerkit.models.test_config import Limit
from testerkit.ui.editor import readings as kit
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor, readings
from tests.test_execution.inner_run import run_pytest
from tests.test_ui.test_editor_sequences import _project

pytest_plugins = ["pytester"]
_REAL_QUERY = readings.MeasurementsQuery
_REPO = Path(__file__).parents[2]


def _row(step: str, value: float, **more: Any) -> dict[str, Any]:
    """One recorded reading: run ``r1`` of unit ``A``, of ``v_rail`` in volts, unless said."""
    run = more.get("run", "r1")
    return {
        "step_name": step,
        "step_path": step,
        "sequence_id": "seq",
        "run_id": run,
        "uut_serial_number": "A",
        "measurement_name": "v_rail",
        "measurement_unit": "V",
        "measurement_value": value,
        "vector_outer_index": "",
        "vector_index": "",
        "step_retry": "0",
        "vector_retry": "",
        **more,
    }


class _Store:
    """The two queries the page asks, over a list of readings."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        # each reading at a time of its own, in the order written
        self.rows = [
            {"measurement_timestamp": datetime(2030, 1, 1, 0, at // 60, at % 60, tzinfo=UTC), **r}
            for at, r in enumerate(rows)
        ]
        self.asked = 0
        self.broken = False

    def __call__(self) -> _Store:
        if self.broken:
            raise OSError("the store does not run")
        return self

    def __enter__(self) -> _Store:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def measurement_identities(self) -> list[MeasurementCombinationsCatalogRow]:
        self.asked += 1
        found = {(r["step_path"], r["measurement_name"]) for r in self.rows}
        return [
            MeasurementCombinationsCatalogRow(step_path=step, measurement_name=name)
            for step, name in found
        ]

    def parametric(
        self, *, y: Any, x: Any, group_by: str, filters: Any, limit: int = 5000
    ) -> list[ParametricRow]:
        self.asked += 1
        steps = filters.string_filters.get("step_name")
        return [
            ParametricRow(x=r[x], y=r["measurement_value"], group=r[group_by])
            for r in self.rows
            if r["measurement_name"] == y.name
            and (not steps or r["step_name"] in steps)
            and r[x] is not None
        ][:limit]


def _read(
    monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, Any]], step: str = "rail"
) -> readings.History:
    monkeypatch.setattr(readings, "MeasurementsQuery", _Store(rows))
    return readings.past_readings(step, "seq", ["v_rail"]).get("v_rail", readings.History())


def _values(history: readings.History) -> list[float]:
    return [r.value for r in history.readings]


def test_two_steps_with_one_measurement_name_do_not_mix(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row("rail", 1.0), _row("other", 2.0)]
    # a step of a called sequence has the step's name, and another path
    rows.append(_row("rail", 3.0, step_path="call/rail"))
    assert _values(_read(monkeypatch, rows)) == [1.0]


def test_two_sequences_with_one_step_name_do_not_mix(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row("rail", 1.0), _row("rail", 2.0, sequence_id="another")]
    assert _values(_read(monkeypatch, rows)) == [1.0]


@pytest.mark.parametrize(
    ("limit", "worst"),
    [
        (Limit(low=1.0), 2.0),
        (Limit(high=10.0), 8.0),
        (Limit(low=1.0, high=10.0), 2.0),
        (Limit(low=3.0, high=10.0), 2.0),
    ],
)
def test_a_run_counts_with_its_worst_vector(
    monkeypatch: pytest.MonkeyPatch, limit: Limit, worst: float
) -> None:
    history = _read(monkeypatch, [_row("rail", v) for v in (5.0, 2.0, 8.0)])
    found = readings.judge(history, limit, "V")
    assert found.marks == [worst]
    assert [u.value for u in found.units] == [worst]
    assert found.units[0].passes is (limit.low is None or worst >= limit.low)


def test_only_the_newest_run_of_a_serial_number_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        _row("rail", 9.0, run="old"),
        _row("rail", 3.0, run="new"),
        _row("rail", 7.0, run="b1", uut_serial_number="B"),
        _row("rail", 8.0, run="none1", uut_serial_number=""),
        _row("rail", 8.5, run="none2", uut_serial_number=""),
    ]
    found = readings.judge(_read(monkeypatch, rows), Limit(high=5.0), "V")
    # a run that names no serial number is a unit of its own
    assert sorted((u.serial, u.value) for u in found.units) == [
        ("", 8.0), ("", 8.5), ("A", 3.0), ("B", 7.0)
    ]  # fmt: skip
    assert sum(not u.passes for u in found.units) == 3


def test_only_the_last_attempt_of_each_vector_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        _row("rail", 80.0, vector_index="0"),
        _row("rail", 1.0, vector_index="0", step_retry="1"),
        _row("rail", 2.0, vector_index="1"),
        _row("rail", 90.0, vector_index="2"),
        _row("rail", 3.0, vector_index="2", vector_retry="1"),
        _row("rail", 70.0, run="other", vector_index="0"),
    ]
    assert _values(_read(monkeypatch, rows)) == [1.0, 2.0, 3.0, 70.0]


def test_a_full_answer_gives_no_readings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kit, "ALL", 3)
    history = _read(monkeypatch, [_row("rail", v) for v in (1.0, 2.0, 3.0)])
    assert history.full and not history.readings


def test_another_prefix_is_converted_and_judged_as_a_run_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        _row("rail", 3300.0, measurement_unit="mV", run="a", uut_serial_number="a"),
        _row("rail", 1.0, measurement_unit="A", run="b", uut_serial_number="b"),
        _row("rail", 3.0, run="c", uut_serial_number="c"),
        # exactly on the limit: converted the way a run converts it, not by a float factor
        _row("rail", 3300.0, measurement_unit="mV", run="d", uut_serial_number="d"),
    ]
    history = _read(monkeypatch, rows)
    found = readings.judge(history, Limit(high=3.3, unit="V"), "V")
    assert found.marks == [3.3, 3.0, 3.3]  # amperes are not drawn against volts
    assert sorted((u.serial, u.passes) for u in found.units) == [
        ("a", True),
        ("c", True),
        ("d", True),
    ]
    assert (found.unjudged, found.other_units) == (1, ["A"])


def test_a_limit_without_a_unit_judges_the_recorded_number(monkeypatch: pytest.MonkeyPatch) -> None:
    history = _read(monkeypatch, [_row("rail", 3300.0, measurement_unit="mV")])
    found = readings.judge(history, Limit(high=4000.0), "")
    assert found.marks == [3300.0] and found.units[0].passes and not found.unjudged


async def test_no_verdict_when_every_reading_is_in_another_unit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        _row("rail", 3.3, measurement_unit="A", run=f"r{n}", uut_serial_number=f"SN{n}")
        for n in range(3)
    ]
    ws = _project(tmp_path, {"tests/test_board.py": _TEST, "sequences/seq.yaml": _SEQ})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    monkeypatch.setattr(readings, "MeasurementsQuery", _Store(rows))
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("3 units recorded in A are not judged", retries=50)
        await user.should_not_see("Would pass")
        await user.should_not_see("Would fail")


# -- the page ------------------------------------------------------------------

_TEST = """\
def test_rail(verify, vin=5.0):
    verify("v_rail", 3.3, unit="V")


def test_two(verify, vin=5.0):
    verify("v_rail", 3.3, unit="V")
"""
_SEQ = """\
steps:
  - name: rail
    test: tests/test_board.py::test_rail
    limits: {v_rail: {low: 1.0, high: 5.0, unit: V}}
  - name: fresh
    test: tests/test_board.py::test_two
    limits: {v_rail: {low: 1.0, high: 5.0, unit: V}}
"""
_PAST = [
    _row("rail", value, run=f"run-{n}", uut_serial_number=f"SN{n}")
    for n, value in enumerate((3.0, 3.1, 4.5, 4.9))
]


def _root() -> None:
    ui.label("root")


def _links(user: User) -> list[str]:
    assert user.client
    return [str(e.props.get("href")) for e in user.client.elements.values() if "href" in e.props]


async def test_the_page_with_past_readings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ui.test_editor_part_page import _save, _type

    ws = _project(tmp_path, {"tests/test_board.py": _TEST, "sequences/seq.yaml": _SEQ})
    store = _Store(_PAST)
    ended: list[Any] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    monkeypatch.setattr(readings, "MeasurementsQuery", store)
    monkeypatch.setattr(kit, "watch_runs", ended.append)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Would pass all of the last 4 units", retries=100)
        asked = store.asked
        _type(user, "rail v_rail high", "4")
        await user.should_see("Would fail 2 of the last 4 units", retries=20)
        await asyncio.sleep(0.2)  # a query would run in a thread
        assert store.asked == asked  # no new query for a typed limit
        await user.should_see("saved limit: 0")
        await user.should_see("SN3")
        await user.should_see("passed before")
        await user.should_see("Newest first")
        assert "/results/run-3" in _links(user)
        _type(user, "rail v_rail high", "6")
        await user.should_see("Closest to the limit", retries=20)
        await user.should_see("1.1 V to spare")

        _save(user, "Change")  # to the Limits tab, which is there whatever the tab
        store.rows += _Store([_row("rail", 7.0, run="late", uut_serial_number="SN9")]).rows
        assert len(ended) == 1
        ended[0]()  # a run has ended: the readings are read again
        await user.should_see("Would fail 1 of the last 5 units", retries=100)

        await user.open("/sequences/seq/edit?select=s|fresh")
        await user.should_see("No readings yet. They appear after the first run.", retries=100)
        await user.should_not_see("Would pass")
        await user.should_not_see("Would fail")


@pytest.mark.parametrize("trouble", ["full", "broken"])
async def test_the_page_works_without_its_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trouble: str
) -> None:
    from tests.test_ui.test_editor_part_page import _type

    ws = _project(tmp_path, {"tests/test_board.py": _TEST, "sequences/seq.yaml": _SEQ})
    store = _Store(_PAST)
    store.broken = trouble == "broken"
    monkeypatch.setattr(kit, "ALL", 3 if trouble == "full" else 100)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    monkeypatch.setattr(readings, "MeasurementsQuery", store)
    said = {"full": "too many readings to show here", "broken": "Past results cannot be read."}
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see(said[trouble], retries=100)
        await user.should_not_see("Would pass")
        _type(user, "rail v_rail high", "4")  # the rest works
        await user.should_see("limit of v_rail changed", retries=50)


async def test_arriving_readings_leave_the_panel_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_ui.test_editor_part_page import _spec_row

    ws = _project(tmp_path, {"tests/test_board.py": _TEST, "sequences/seq.yaml": _SEQ})
    store, held = _Store(_PAST), threading.Event()

    def slow() -> _Store:
        held.wait(10)
        return store

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    monkeypatch.setattr(readings, "MeasurementsQuery", slow)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("reading past results…", retries=100)
        field = _spec_row(user, "v_rail: High")
        held.set()
        await user.should_see("Would pass all of the last 4 units", retries=100)
        assert _spec_row(user, "v_rail: High") is field  # what is typed in it stays


# -- the real store ------------------------------------------------------------


def test_the_readings_of_real_runs(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    sequence = f"history_{uuid.uuid4().hex[:8]}"
    pytester.makeini(
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    (pytester.path / "tests").mkdir()
    (pytester.path / "tests" / "test_rail.py").write_text(
        'def test_rail(verify, vin):\n    verify("v_rail", vin, unit="V")\n'
    )
    (pytester.path / "sequences").mkdir()
    (pytester.path / "sequences" / f"{sequence}.yaml").write_text(
        textwrap.dedent(
            """
            steps:
              - name: swept
                test: tests/test_rail.py::test_rail
                sweeps: [{vin: [1.0, 2.0]}]
              - name: test_rail
                test: tests/test_rail.py::test_rail
                params: {vin: 9.0}
            """
        )
    )
    serials = [uuid.uuid4().hex for _ in range(2)]
    for serial in [*serials, serials[0]]:
        run_pytest(
            pytester,
            "--sequence",
            sequence,
            f"--uut-serial-number={serial}",
            f"--data-dir={resolve_data_dir(_REPO / 'data')}",
        ).assert_outcomes(passed=3)
    # a run with no sequence, whose step has the name of a sequence step
    (pytester.path / "tests" / "test_plain.py").write_text(
        'def test_rail(verify):\n    verify("v_rail", 5.0, unit="V")\n'
    )
    run_pytest(
        pytester, "tests/test_plain.py", f"--data-dir={resolve_data_dir(_REPO / 'data')}"
    ).assert_outcomes(passed=1)
    monkeypatch.chdir(_REPO)
    monkeypatch.setattr(readings, "MeasurementsQuery", _REAL_QUERY)
    history = readings.past_readings("swept", sequence, ["v_rail"])["v_rail"]
    assert sorted(_values(history)) == [1.0, 1.0, 1.0, 2.0, 2.0, 2.0]
    assert {r.serial for r in history.readings} == set(serials)
    assert {r.unit for r in history.readings} == {"V"}
    found = readings.judge(history, Limit(high=1.5), "V")
    assert found.marks == [2.0, 2.0, 2.0] and len(found.units) == 2
    assert all(uuid.UUID(u.run) and not u.passes for u in found.units)
    assert _values(readings.past_readings("test_rail", sequence, ["v_rail"])["v_rail"]) == [9.0] * 3
    assert readings.past_readings("swept", "another_sequence", ["v_rail"]) == {}


def test_the_readings_of_a_real_retried_run(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    sequence = f"retried_{uuid.uuid4().hex[:8]}"
    pytester.makeini(
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    (pytester.path / "tests").mkdir()
    (pytester.path / "tests" / "test_again.py").write_text(
        "TRIED = []\n\n\n"
        "def test_again(verify, vin):\n"
        "    TRIED.append(vin)\n"
        '    verify("v_rail", vin if TRIED.count(vin) > 1 else 80.0, unit="V")\n'
    )
    (pytester.path / "sequences").mkdir()
    (pytester.path / "sequences" / f"{sequence}.yaml").write_text(
        textwrap.dedent(
            """
            steps:
              - name: again
                test: tests/test_again.py::test_again
                sweeps: [{vin: [1.0, 2.0]}]
                retry: {max_retries: 1}
                limits:
                  v_rail: {high: 5, unit: V}
            """
        )
    )
    run_pytest(
        pytester,
        "--sequence",
        sequence,
        f"--uut-serial-number={uuid.uuid4().hex}",
        f"--data-dir={resolve_data_dir(_REPO / 'data')}",
    )
    monkeypatch.chdir(_REPO)
    monkeypatch.setattr(readings, "MeasurementsQuery", _REAL_QUERY)
    found: dict[str, readings.History] = {}
    for _ in range(100):  # the store takes the run in after it ends
        found = readings.past_readings("again", sequence, ["v_rail"])
        if found:
            break
        time.sleep(0.05)
    assert sorted(_values(found["v_rail"])) == [1.0, 2.0]
