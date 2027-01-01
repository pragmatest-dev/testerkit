"""A click on a column heading of Results or UUTs sorts all rows, not only the page's (#273).

The runs are saved to the project's data folder; each test reads by the unique part or serial
numbers it saved.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from uuid import uuid4

import pytest
from nicegui import ui
from nicegui.testing import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.runs_query import RUN_SORTS, RunsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.models import RunSummary
from testerkit.ui.pages.results.list import _SORT_KEYS, _row_for_run
from testerkit.ui.shared import services
from testerkit.ui.shared.components import data_table
from tests.test_measurements_query.test_measurements_query_sql import _row, _write_measurements
from tests.test_ui.test_run_list_refresh import _until
from tests.test_ui.test_subscribe_with_refresh import _FakeEventStore

# serial, outcome, start hour, end hour (None: still running), station name, phase
_RUNS = [
    ("b", "passed", 10, 15, "Zulu", "production"),
    ("A", "failed", 11, 12, "alpha", "validation"),
    ("c", "terminated", 12, 13, "Mike", "development"),
    ("d", None, 13, None, "bravo", "production"),
    ("e", "errored", 14, 20, "alpha", "burn_in"),
]


@pytest.fixture(scope="module")
def saved() -> str:
    """The part number of the five runs."""
    part = f"TEST-SORT-{uuid4().hex[:8]}"
    rows = []
    for serial, outcome, start, end, station, phase in _RUNS:
        row = _row(
            run_id=f"sort-{uuid4()}",
            uut_part_number=part,
            uut_serial=f"{part}-{serial}",
            run_started_at=f"2026-02-01T{start}:00:00",
            run_ended_at=f"2026-02-01T{end or start}:30:00",
            station_name=station,
            test_phase=phase,
        )
        changes: dict[str, object] = {"run_outcome": outcome, "uut_lot_number": f"lot-{serial}"}
        if end is None:
            changes["run_ended_at"] = None
        rows.append(row.model_copy(update=changes))
    folder = resolve_data_dir() / "runs" / "test-list-sorting" / "2026-02-01"
    for number, row in enumerate(rows):
        _write_measurements(folder, [row], filename=f"{part}-{number}.parquet")
    return part


def _pages(part: str, sort: tuple[str, bool] | None) -> list:
    """The runs read two at a time."""
    with RunsQuery() as q:
        return [
            run
            for offset in (0, 2, 4)
            for run in q.list_recent(
                limit=2,
                offset=offset,
                include_incomplete=True,
                uut_part_number=part,
                _sort=sort,
            )
        ]


def _serials(runs: list) -> str:
    return "".join(run.uut_serial_number[-1] for run in runs)


def test_the_default_order_is_newest_first(saved: str) -> None:
    assert _serials(_pages(saved, None)) == "edcAb"


@pytest.mark.parametrize("descending", [False, True])
@pytest.mark.parametrize("key", sorted(RUN_SORTS))
def test_every_sort_covers_all_rows(saved: str, key: str, descending: bool) -> None:
    assert sorted(_serials(_pages(saved, (key, descending)))) == sorted("Abcde")


def test_sorts_order_all_rows(saved: str) -> None:
    assert _serials(_pages(saved, ("uut_serial_number", False))) == "Abcde"
    assert _serials(_pages(saved, ("uut_serial_number", True))) == "edcbA"
    assert _serials(_pages(saved, ("started_at", False))) == "bAcde"


def test_a_run_that_has_not_ended_comes_last_either_way(saved: str) -> None:
    assert _serials(_pages(saved, ("ended_at", False))) == "Acbed"
    assert _serials(_pages(saved, ("ended_at", True))) == "ebcAd"


@pytest.mark.parametrize("column", ["outcome", "station", "phase"])
def test_a_worded_column_is_ordered_by_the_words_it_shows(saved: str, column: str) -> None:
    runs = _pages(saved, (_SORT_KEYS[column], False))
    summaries = [services._run_row_to_summary(run) for run in runs]  # noqa: SLF001
    shown = [_row_for_run(run, {}, {})[column].lower() for run in summaries]
    assert shown == sorted(shown)


def test_an_unknown_sort_never_reaches_sql() -> None:
    with RunsQuery() as q, pytest.raises(ValueError, match="cannot sort"):
        q.list_recent(_sort=("run_id; DROP TABLE runs", False))


def test_a_cursor_takes_no_sort() -> None:
    with RunsQuery() as q, pytest.raises(ValueError, match="takes no sort"):
        q.list_recent(_sort=("ended_at", False), _after=("2026-01-01T00:00:00+00:00", "r"))


@pytest.mark.parametrize("descending", [False, True])
@pytest.mark.parametrize("key", sorted(services.UUT_SORTS))
def test_every_uut_sort_orders_the_units(saved: str, key: str, descending: bool) -> None:
    units = services.uuts_from_runs(sort=(key, descending))
    mine = [unit for unit in units if unit.part_number == saved]
    assert len(mine) == 5
    values = [getattr(unit, key) for unit in units if getattr(unit, key) not in (None, "")]
    assert values
    if isinstance(values[0], str):
        values = [value.lower() for value in values]
    assert values == sorted(values, reverse=descending)


def test_uut_pages_follow_the_last_run(saved: str) -> None:
    units = services.uuts_from_runs(sort=("last_run", False))
    mine = [unit.serial[-1] for unit in units if unit.part_number == saved]
    assert mine == list("bAcde")


async def test_a_new_sort_reaches_the_query_and_starts_at_page_one() -> None:
    asked: list[tuple] = []
    told: list[object] = []

    def _fetch(page: int, rpp: int, sort: tuple[str, bool] | None) -> tuple[list[dict], int]:
        asked.append((page, sort))
        return [{"id": 1}], 500

    def _page() -> None:
        data_table(
            [{"name": "id", "label": "Id", "field": "id", "sortable": True}],
            [{"id": 1}],
            row_key="id",
            total_rows=500,
            fetch_page=_fetch,
            on_sort=told.append,
        )

    async with user_simulation(root=_page) as user:
        await user.open("/")
        (table,) = user.find(ui.table).elements
        request = UserInteraction(user, {table}, None)

        def _ask(page: int, sort_by: str | None, descending: bool = False) -> None:
            pagination = {"page": page, "rowsPerPage": 50, "sortBy": sort_by}
            request.trigger("request", {"pagination": {**pagination, "descending": descending}})

        _ask(3, None)
        _ask(3, "id", True)
        _ask(2, "id", True)
        _ask(2, None)
        assert asked == [(3, None), (1, ("id", True)), (2, ("id", True)), (1, None)]
        assert told == [("id", True), None]


async def test_results_opens_in_the_addresss_order_and_a_live_refresh_keeps_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeEventStore()
    sorts: list[object] = []

    def _recent(**kwargs: object) -> list[RunSummary]:
        sorts.append(kwargs["sort"])
        return [RunSummary(run_id="r1")]

    monkeypatch.setattr(EventStore, "get_shared", lambda *_args: store)
    monkeypatch.setattr(services, "get_recent_runs", _recent)
    monkeypatch.setattr(services, "count_recent_runs", lambda **_: 1)
    monkeypatch.setattr(services, "step_counts", lambda _ids: {})

    async with user_simulation(main_file=Path(__file__).parent / "results_page_main.py") as user:
        await user.open("/results?sort=serial&dir=desc")
        await _until(lambda: store.subscriber_count)
        store.emit({"event_type": "run.started"})
        await _until(lambda: len(sorts) > 1)
        assert set(sorts) == {("uut_serial_number", True)}


async def test_a_sort_clicked_during_a_live_refresh_is_not_overwritten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeEventStore()
    sorts: list[object] = []
    reading, clicked = threading.Event(), threading.Event()

    def _recent(**kwargs: object) -> list[RunSummary]:
        sorts.append(kwargs["sort"])
        if len(sorts) == 2:  # the live refresh: hold its answer until the viewer has clicked
            reading.set()
            clicked.wait(10)
        return [RunSummary(run_id="sorted" if kwargs["sort"] else "newest")]

    monkeypatch.setattr(EventStore, "get_shared", lambda *_args: store)
    monkeypatch.setattr(services, "get_recent_runs", _recent)
    monkeypatch.setattr(services, "count_recent_runs", lambda **_: 1)
    monkeypatch.setattr(services, "step_counts", lambda _ids: {})

    async with user_simulation(main_file=Path(__file__).parent / "results_page_main.py") as user:
        await user.open("/results")
        await _until(lambda: store.subscriber_count)
        (table,) = user.find(ui.table).elements
        store.emit({"event_type": "run.started"})
        await _until(reading.is_set)
        pagination = {"page": 1, "rowsPerPage": 50, "sortBy": "serial", "descending": False}
        UserInteraction(user, {table}, None).trigger("request", {"pagination": pagination})
        await _until(lambda: len(sorts) == 3)
        clicked.set()
        await _until(lambda: len(sorts) == 4)  # read again, in the clicked order
        await asyncio.sleep(0.1)
        assert [row["full_run_id"] for row in table.rows] == ["sorted"]
        assert sorts[-1] == ("uut_serial_number", False)
