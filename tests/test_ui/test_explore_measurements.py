"""The Measurements page (D28 P7): presets, cells, table, prompt, trend, drill-down, development
chip, retried attempts and URL state.

The page is a thin shell over pure helpers (``explore_model``, ``explore_chart``) and fetch
functions that read through ``MeasurementsQuery``; these tests drive those against real
ingested runs on the canonical singleton runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

import asyncio
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import pytest
from nicegui import ui
from nicegui.events import GenericEventArguments, handle_event
from nicegui.testing.user import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.measurement_facets import FieldRef
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import (
    InputSetCell,
    InputSetsCatalogRow,
    MeasurementCombinationsCatalogRow,
    StatsPart,
)
from testerkit.data.run_store import RunStore
from testerkit.ui.pages import explore as page
from testerkit.ui.pages import explore_model as model
from testerkit.ui.pages.explore_chart import (
    _PALETTE,
    build_option,
    build_parametric_plan,
    build_trend_plan,
    quartiles,
    raw_box_option,
)
from testerkit.ui.pages.explore_model import (
    CELL_LIMIT,
    DEFAULT_WINDOW_DAYS,
    TREND_LIMIT,
    Cell,
    ExploreState,
    InputSetInfo,
    apply_selection,
    cell_limit_prompt,
    default_preset,
    facet_prompt,
    margin,
    merge_cells,
    parse_input_set,
    preset_availability,
    resolve_preset,
    state_from_query,
    state_to_params,
    trend_prompt,
    varying_inputs,
    worst_first,
)
from tests.test_read_models import _Meas, _synthetic_run

_DAY1 = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)
_DAY2 = _DAY1 + timedelta(days=1)
_DATA_DIR = str(resolve_data_dir())


def _ingest(
    ms: list[_Meas],
    part: str | None,
    started: datetime,
    station: str,
    phase: str | None = "production",
    bench: str | None = "STA-RM-1",
):
    runs_dir = resolve_data_dir() / "runs" / "test-explore-measurements"
    # a run may have no part or phase: the event models allow it, the helper just types them str
    path, _ = _synthetic_run(
        Path("."),
        ms,
        part=cast(str, part),
        started=started,
        station=station,
        bench=bench,
        phase=cast(str, phase),
        output_dir=runs_dir,
    )
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


def _vec(i: int, vin: float, load: float, value: float, **kw) -> _Meas:
    return _Meas(
        value=value,
        vector_index=i,
        inputs={"vin": vin, "load": load},
        pin="OUT1",
        low=kw.pop("low", 3.0),
        high=kw.pop("high", 6.0),
        **kw,
    )


@pytest.fixture(scope="session")
def explore_part() -> str:
    """Two stations, four input sets (vin x load), a failure, a margin, a retried vector."""
    name = f"PN-EXPLORE-{uuid4().hex[:8]}"
    _ingest(
        [
            _vec(0, 3.3, 1.0, 3.4, outputs={"v_read": 3.39}),
            _vec(1, 5.0, 1.0, 9.0, outcome="failed"),
            _vec(2, 5.0, 2.0, 5.0),
            _vec(3, 3.3, 2.0, 3.5, vector_retry=0),
            _vec(3, 3.3, 2.0, 3.6, vector_retry=1),
        ],
        name,
        _DAY1,
        "bench-a",
    )
    _ingest(
        [_vec(0, 3.3, 1.0, 3.2), _vec(1, 5.0, 1.0, 5.9), _vec(2, 5.0, 2.0, 5.1)],
        name,
        _DAY2,
        "bench-b",
    )
    return name


def _state(part: str, **kw) -> ExploreState:
    base = dict(
        step_path="sum/step",
        measurement_name="v_out",
        uut_pin="OUT1",
        part=part,
        since="2026-09-26",
    )
    return ExploreState(**{**base, **kw})


def _view(part: str, **kw) -> page.ViewData:
    return page._fetch_view(_DATA_DIR, _state(part, **kw))


def _unique() -> tuple[str, str]:
    """A measurement name and a station no other test uses: the data is isolated by identity,
    so it holds no part (or phase) the test did not give it."""
    tag = uuid4().hex[:8]
    return f"v_{tag}", f"bench-{tag}"


def _isolated_state(name: str, station: str, **kw) -> ExploreState:
    return ExploreState(
        step_path="sum/step",
        measurement_name=name,
        uut_pin="OUT1",
        station_hostname=station,
        since="2026-09-26",
        **kw,
    )


@pytest.fixture
async def explore_user():
    """A simulated browser on the real page. The Phase memory reads no stored value."""
    main = Path(__file__).parent / "explore_page_main.py"
    async with user_simulation(main_file=main) as user:
        user.javascript_rules[re.compile(r".*testerkit\.explore\.phases.*getItem.*", re.S)] = (
            lambda _: None
        )
        yield user


def _explore_url(part: str | None = None, **params: str) -> str:
    query = {"step": "sum/step", "measurement": "v_out", "pin": "OUT1", "since": "2026-09-26"}
    if part:
        query["part"] = part
    query.update(params)
    return "/explore?" + "&".join(f"{k}={v}" for k, v in query.items())


async def _until(check, what: str, timeout: float = 60.0) -> None:
    """Wait for ``check()`` to hold; a fixed sleep raced the render on a busy box."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        try:
            if check():
                return
        except (AssertionError, StopIteration, IndexError):
            pass
        if loop.time() > deadline:
            raise AssertionError(f"{what} did not happen within {timeout}s")
        await asyncio.sleep(0.05)


async def _see(
    user: User, target: str = "", *, marker: str | None = None, timeout: float = 60.0
) -> None:
    """Wait until the page shows ``target`` (text) or ``marker``. The page reads through the
    daemon, so how long that takes follows the machine's load: wait for the condition itself
    up to a generous bound, not for a fixed number of polls."""
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        try:
            if marker is not None:
                await user.should_see(marker=marker, retries=1)
            else:
                await user.should_see(target, retries=1)
            return
        except AssertionError:
            if asyncio.get_running_loop().time() > deadline:
                raise


def _cells(data: page.ViewData, **kw) -> list[Cell]:
    return merge_cells(data.rows, **kw)


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------


def test_four_presets_with_dimming_reasons() -> None:
    reasons = preset_availability(["load", "vin"], station_count=1, set_count=4)
    assert set(reasons) == {"conditions", "multivari", "trend", "stations"}
    assert reasons["conditions"] is None and reasons["trend"] is None
    assert "three varying inputs" in (reasons["multivari"] or "")
    assert "Only one hostname and station definition" in (reasons["stations"] or "")
    full = preset_availability(["a", "b", "c"], station_count=2, set_count=8)
    assert all(r is None for r in full.values())
    one = preset_availability([], station_count=1, set_count=1)
    assert one["conditions"] is not None and one["trend"] is None


def test_default_preset_is_conditions_when_inputs_vary_and_trend_when_one_set() -> None:
    assert default_preset(["vin"]) == "conditions"
    assert default_preset([]) == "trend"
    reasons = preset_availability([], 1, 1)
    # a dimmed preset requested in the URL falls back to the default
    assert resolve_preset("conditions", [], reasons) == "trend"
    assert resolve_preset("stations", ["vin"], preset_availability(["vin"], 1, 2)) == "conditions"
    assert resolve_preset("trend", ["vin"], preset_availability(["vin"], 1, 2)) == "trend"


# ---------------------------------------------------------------------------
# Cells-first opening view
# ---------------------------------------------------------------------------


def test_identity_label_is_name_then_pin() -> None:
    rows = [
        MeasurementCombinationsCatalogRow(
            step_path="s/a", measurement_name="v_out", uut_pin="OUT1", uut_part_number="P"
        ),
        MeasurementCombinationsCatalogRow(
            step_path="s/a", measurement_name="v_out", uut_pin="OUT2", uut_part_number="P"
        ),
        MeasurementCombinationsCatalogRow(
            step_path="s/a", measurement_name="v_out", uut_pin="OUT1", uut_part_number="Q"
        ),
    ]
    assert list(page.identity_options(rows).values()) == ["v_out · OUT1", "v_out · OUT2"]


def test_opening_view_reads_cells_and_input_sets(explore_part: str) -> None:
    data = _view(explore_part)
    assert data.development == "hidden"  # another phase exists: development is left out
    sets = {s.code: s for s in data.sets.values()}
    in_view = [sets[r.input_set_code] for r in data.rows]
    varying = varying_inputs(in_view)
    assert varying == ["load", "vin"]  # by name: the first is the default X
    assert default_preset(varying) == "conditions"
    cells = _cells(data)
    assert len(cells) == 4  # two stations folded: one cell per input set and limit set
    plan = build_parametric_plan(
        cells, data.sets, x_input=varying[0], facet_by=None, group_by=None, y_name="v_out (V)"
    )
    assert plan.x_kind == "value" and plan.x_name == "load"
    option = build_option(plan)
    # summary cells only: every series is a custom (bar + box + tick) series, no lines
    assert {s["type"] for s in option["series"]} == {"custom"}
    assert all(s[":renderItem"] for s in option["series"])


def test_cells_are_drawn_without_connecting_lines_unless_connect(explore_part: str) -> None:
    data = _view(explore_part)
    cells = _cells(data)
    kwargs: dict[str, Any] = dict(x_input="vin", facet_by=None, group_by=None, y_name="v")
    plain = build_option(build_parametric_plan(cells, data.sets, **kwargs))
    assert "line" not in {s["type"] for s in plain["series"]}
    means = build_option(build_parametric_plan(cells, data.sets, connect="means", **kwargs))
    assert "line" in {s["type"] for s in means["series"]}
    envelope = build_option(build_parametric_plan(cells, data.sets, connect="envelope", **kwargs))
    assert sum(s["type"] == "line" for s in envelope["series"]) > 1
    # not offered for a category X: text inputs draw no connection
    text_sets = {
        c: InputSetInfo(code=c, values={"mode": m}, units={}) for c, m in (("a", "x"), ("b", "y"))
    }
    cat_cells = [Cell(c, None, None, None, None, None, None, cells[0].stats, 0) for c in text_sets]
    cat = build_parametric_plan(
        cat_cells,
        text_sets,
        x_input="mode",
        facet_by=None,
        group_by=None,
        y_name="v",
        connect="means",
    )
    assert cat.x_kind == "category" and cat.connect == ""


def test_limits_are_always_in_the_drawn_data(explore_part: str) -> None:
    data = _view(explore_part)
    plan = build_parametric_plan(
        _cells(data), data.sets, x_input="vin", facet_by=None, group_by=None, y_name="v"
    )
    items = [i for s in build_option(plan)["series"] for i in s["data"]]
    assert all(i["value"][6] == 3.0 and i["value"][7] == 6.0 for i in items)  # low, high
    low, high = plan.y_range  # type: ignore[misc]
    assert low < 3.0 and high > 9.0  # the range holds the limits and the failed value


# ---------------------------------------------------------------------------
# Table: worst first, with margin
# ---------------------------------------------------------------------------


def test_table_is_worst_first_with_margin(explore_part: str) -> None:
    ordered = worst_first(_cells(_view(explore_part)))
    assert ordered[0].failures == 1  # the failed vin=5 / load=1 cell leads
    worst = margin(ordered[0])
    assert worst is not None and worst < 0  # 9.0 is over the high limit
    assert [c.failures for c in ordered] == sorted((c.failures for c in ordered), reverse=True)
    rest = [m for m in (margin(c) for c in ordered[1:]) if m is not None]
    assert rest == sorted(rest)  # then the smallest margin first
    # margin = min(vmin - low, high - vmax)
    c = ordered[1]
    assert margin(c) == pytest.approx(
        min(c.stats.vmin - c.limit_low, c.limit_high - c.stats.vmax)  # type: ignore[operator]
    )
    assert margin(Cell("x", None, None, None, None, None, None, c.stats, 0)) is None  # no limits


def test_group_by_splits_cells_by_station(explore_part: str) -> None:
    data = _view(explore_part)
    folded = _cells(data)
    by_station = _cells(data, group_by="station")
    assert {c.group for c in by_station} == {"bench-a · STA-RM-1", "bench-b · STA-RM-1"}
    assert len(by_station) > len(folded)
    assert sum(c.stats.n for c in by_station) == sum(c.stats.n for c in folded)
    assert {c.group for c in _cells(data, group_by="outcome")} == {"passed", "failed"}


# ---------------------------------------------------------------------------
# Prompts are real empty states
# ---------------------------------------------------------------------------


def _sets_in_view(data: page.ViewData) -> list[InputSetInfo]:
    codes = {r.input_set_code for r in data.rows}
    return [s for c, s in data.sets.items() if c in codes]


def test_trend_without_a_selected_value_asks_to_narrow_with_counts(explore_part: str) -> None:
    in_view = _sets_in_view(_view(explore_part))
    varying = varying_inputs(in_view)
    prompt = trend_prompt(in_view, {}, varying)
    assert prompt is not None
    assert prompt.title == "Select a condition value to see trends"
    assert "4 input sets" in prompt.message  # the cause
    by_input = dict(prompt.narrow_by)  # the next step: each free input's values with set counts
    # (value key, label, sets left): the key is exact (a float keeps its decimal point)
    assert by_input["vin"] == [("3.3", "3.3", 2), ("5.0", "5", 2)]
    assert by_input["load"] == [("1.0", "1", 2), ("2.0", "2", 2)]
    # one chosen value leaves fewer sets, so the trend can draw
    assert trend_prompt(in_view, {"vin": ["3.3"]}, varying) is None
    # a chosen input is not offered again
    narrowed = model.narrow_by_options(in_view, {"vin": ["3.3"]}, varying)
    assert [name for name, _ in narrowed] == ["load"]
    assert len(apply_selection(in_view, {"vin": ["3.3"], "load": ["2.0"]})) == 1


def test_trend_over_the_limit_and_one_set_cases() -> None:
    many = [
        InputSetInfo(code=f"c{i}", values={"vin": float(i)}, units={})
        for i in range(TREND_LIMIT + 1)
    ]
    chosen = {"vin": [model.value_key(float(i)) for i in range(TREND_LIMIT + 1)]}
    over = trend_prompt(many, chosen, ["vin"])
    assert over is not None and "draws at most" in over.message
    one = [InputSetInfo(code="only", values={"vin": 5.0}, units={})]
    assert trend_prompt(one, {}, []) is None  # one set: it is selected already


def test_facet_needs_a_selection_and_the_cell_limit_prompts(explore_part: str) -> None:
    in_view = _sets_in_view(_view(explore_part))
    varying = varying_inputs(in_view)
    prompt = facet_prompt(in_view, {}, varying, "load")
    assert prompt is not None and "load" in prompt.title
    assert "vin" in dict(prompt.narrow_by) and "load" not in dict(prompt.narrow_by)
    assert facet_prompt(in_view, {"vin": ["5.0"]}, varying, "load") is None
    big = cell_limit_prompt(CELL_LIMIT + 1, in_view, {}, varying)
    assert big is not None and f"{CELL_LIMIT:,}" in big.message
    assert cell_limit_prompt(CELL_LIMIT, in_view, {}, varying) is None


def test_view_reads_the_day_label_for_its_window(
    explore_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict] = []
    real = page.MeasurementsQuery.station_day_label

    def spy(self, **kw):
        seen.append(kw)
        return real(self, **kw)

    monkeypatch.setattr(page.MeasurementsQuery, "station_day_label", spy)
    _view(explore_part, since="2026-09-20", until="2026-09-30")
    assert seen == [
        {
            "uut_part_number": explore_part,
            "station_hostname": None,
            "station_definition": None,
            "since": "2026-09-20",
            "until": "2026-09-30",
        }
    ]


def test_empty_window_is_a_real_state(explore_part: str) -> None:
    data = page._fetch_view(_DATA_DIR, _state(explore_part, since="2030-01-01"))
    assert data.rows == []  # the page renders its "No readings ... in this window" card


# ---------------------------------------------------------------------------
# Trend by day, then raw values, then the run
# ---------------------------------------------------------------------------


def test_trend_reads_per_day_cells(explore_part: str) -> None:
    data = _view(explore_part)
    days = page._fetch_days(_DATA_DIR, data.request)
    assert {d.day for d in days} == {date(2026, 9, 26), date(2026, 9, 27)}
    in_view = _sets_in_view(data)
    codes = {s.code for s in apply_selection(in_view, {"vin": ["3.3"], "load": ["1.0"]})}
    day_cells = merge_cells(days, by_day=True, codes=codes)
    assert {c.day for c in day_cells} == {date(2026, 9, 26), date(2026, 9, 27)}
    plan = build_trend_plan(day_cells, data.sets, group_by=None, y_name="v_out (V)")
    assert plan.x_name == "UTC day"  # the runs recorded no offset
    assert data.day_label == "UTC day"
    labelled = build_trend_plan(
        day_cells, data.sets, group_by=None, y_name="v_out (V)", day_label="Day (station time)"
    )
    assert labelled.x_name == "Day (station time)"
    assert plan.x_kind == "time" and len(plan.cells) == 2
    assert float(plan.cells[0].x) < float(plan.cells[1].x)  # a UTC day each, ms
    assert {s["type"] for s in build_option(plan)["series"]} == {"custom"}  # no joined line


def test_drill_down_reads_a_days_raw_values_with_included_fields(explore_part: str) -> None:
    data = _view(explore_part)
    info = next(s for s in _sets_in_view(data) if s.values == {"vin": 3.3, "load": 1.0})
    cell = next(c for c in _cells(data) if c.code == info.code)
    request = page.raw_request(
        data,
        _state(explore_part),
        cell,
        day=date(2026, 9, 26),
        include=[FieldRef.output("v_read")],
    )
    rows = page._fetch_raw(_DATA_DIR, request)
    assert not isinstance(rows, str)
    assert [r.measurement_value for r in rows] == [3.4]
    assert rows[0].outputs == {"v_read": 3.39}
    assert rows[0].attempt == "final" and rows[0].run_id  # the row opens its run
    whole = page._fetch_raw(
        _DATA_DIR, page.raw_request(data, _state(explore_part), cell, day=None, include=[])
    )
    assert not isinstance(whole, str)
    values = [r.measurement_value for r in whole if r.measurement_value is not None]
    assert sorted(values) == [3.2, 3.4]  # both days of the cell
    box = raw_box_option(values, name="2", unit="V", limits=(3.0, 6.0))
    assert box["series"][0]["type"] == "boxplot"  # box plots live only in the drill-down panel
    assert quartiles([1.0, 2.0, 3.0, 4.0, 5.0]) == (1.0, 2.0, 3.0, 4.0, 5.0)


def test_drill_down_shows_included_whole_numbers_exactly() -> None:
    name, station = _unique()
    read = {"big": 2**64 + 1, "wide": 2**53 + 1, "small": -7, "text": "007"}
    meas = _Meas(value=3.4, vector_index=0, inputs={"vin": 3.3}, pin="OUT1", outputs=read)
    meas.name = name
    _ingest([meas], None, _DAY1, station)
    state = _isolated_state(name, station)
    data = page._fetch_view(_DATA_DIR, state)
    [cell] = _cells(data)
    include = [FieldRef.output(n) for n in read]
    rows = page._fetch_raw(
        _DATA_DIR, page.raw_request(data, state, cell, day=None, include=include)
    )
    assert not isinstance(rows, str)
    [row] = rows
    assert row.outputs == {**read, "small": -7.0}
    shown = [model.format_value(row.outputs[n]) for n in read]
    assert shown == [str(2**64 + 1), str(2**53 + 1), "-7", "007"]


def test_raw_request_matches_a_grouped_cell_exactly(explore_part: str) -> None:
    data = _view(explore_part)
    state = _state(explore_part, group_by="station")
    cells = _cells(data, group_by="station")
    cell = next(
        c for c in cells if c.group == "bench-b · STA-RM-1" and c.stats.mean == pytest.approx(3.2)
    )
    rows = page._fetch_raw(_DATA_DIR, page.raw_request(data, state, cell, day=None, include=[]))
    assert not isinstance(rows, str)
    assert [r.measurement_value for r in rows] == [3.2]
    assert {r.station_hostname for r in rows} == {"bench-b"}


def test_a_drill_down_keeps_two_definitions_on_one_computer_apart() -> None:
    name, host = _unique()
    for value, bench in ((1.0, "d1"), (2.0, "d2"), (3.0, "")):
        _ingest([_Meas(name=name, value=value, pin="OUT1")], None, _DAY1, host, bench=bench)
    state = _isolated_state(name, host, group_by="station")
    data = page._fetch_view(_DATA_DIR, state)
    cells = _cells(data, group_by="station")

    read = {}
    for cell in cells:
        rows = page.fetch_cell_rows(_DATA_DIR, data, state, cell, day=None, include=[])
        assert not isinstance(rows, str)
        read[cell.group] = [r.measurement_value for r in rows]

    assert read == {f"{host} · d1": [1.0], f"{host} · d2": [2.0], host: [3.0]}


def test_an_old_station_link_still_picks_the_hostname() -> None:
    assert state_from_query({"station": ["bench-a"]}).station_hostname == "bench-a"
    assert state_from_query({"station_hostname": ["bench-b"]}).station_hostname == "bench-b"


# ---------------------------------------------------------------------------
# Retried attempts
# ---------------------------------------------------------------------------


def test_include_retried_attempts_adds_the_superseded_vector(explore_part: str) -> None:
    final = _view(explore_part)
    retried = _view(explore_part, include_retried=True)
    assert {r.attempt for r in final.rows} == {"final"}
    assert {r.attempt for r in retried.rows} == {"final", "retried"}
    assert sum(r.row_count for r in retried.rows) == sum(r.row_count for r in final.rows) + 1
    # the raw rows say which attempt each is
    cell = next(c for c in _cells(retried) if c.stats.mean == pytest.approx(3.55))
    raw = page._fetch_raw(
        _DATA_DIR,
        page.raw_request(
            retried, _state(explore_part, include_retried=True), cell, day=None, include=[]
        ),
    )
    assert not isinstance(raw, str)
    assert {r.attempt for r in raw} == {"final", "retried"}


# ---------------------------------------------------------------------------
# Development rule: the chip
# ---------------------------------------------------------------------------


def test_development_hidden_only_when_other_phases_exist() -> None:
    mixed = f"PN-EXPLORE-MIX-{uuid4().hex[:8]}"
    dev_only = f"PN-EXPLORE-DEV-{uuid4().hex[:8]}"
    for name, phases in ((mixed, ("production", "development")), (dev_only, ("development",))):
        for phase in phases:
            _ingest(
                [_vec(0, 5.0, 1.0, 4.0 if phase == "production" else 4.5)],
                name,
                _DAY1,
                "bench-a",
                phase=phase,
            )
    hidden = _view(mixed)
    assert hidden.development == "hidden"  # the chip shows
    assert {r.test_phase for r in hidden.rows} == {"production"}  # development is left out
    assert sum(r.row_count for r in hidden.rows) == 1
    only = _view(dev_only)
    assert only.development == "only"  # the note shows instead, development is drawn
    assert sum(r.row_count for r in only.rows) == 1
    everything = _view(mixed, phases=["all"])  # the chip's click
    assert everything.development == "none" and sum(r.row_count for r in everything.rows) == 2
    picked = _view(mixed, phases=["development"])
    assert picked.request.test_phase == ["development"]
    assert sum(r.row_count for r in picked.rows) == 1


def test_development_rule_is_decided_from_the_cells_own_phases() -> None:
    dev, prod = "development", "production"
    assert model.development_view([], [dev, prod]) == "hidden"
    assert model.development_view([], [dev]) == "only"
    assert model.development_view([], [prod]) == "hidden"  # something else exists: the chip shows
    assert model.development_view([], []) == "none"
    # a run with no phase is another phase: it hides development, and it stays visible
    assert model.development_view([], [dev, None]) == "hidden"
    # a picked phase (or "all") is the viewer's own choice: the rule does not apply
    assert model.development_view(["all"], [dev, prod]) == "none"
    assert model.development_view(["development"], [dev]) == "none"


def test_dropping_development_keeps_rows_with_no_phase() -> None:
    def cell(phase: str | None) -> InputSetCell:
        return InputSetCell(
            step_path="s",
            measurement_name="m",
            input_set_code="c",
            attempt="final",
            test_phase=phase,
            row_count=1,
            n=1,
            mean=1.0,
            m2=0.0,
            vmin=1.0,
            vmax=1.0,
        )

    rows = [cell("development"), cell(None), cell("production")]
    kept = model.drop_development(rows, "hidden")
    assert [r.test_phase for r in kept] == [None, "production"]
    assert model.drop_development(rows, "only") == rows
    assert model.drop_development(rows, "none") == rows
    assert model.picked_phases(["all"]) is None
    assert model.picked_phases(["validation", "all"]) is None
    assert model.picked_phases(["validation"]) == ["validation"]
    assert model.picked_phases([]) is None


def test_a_development_only_measurement_is_shown_with_its_note() -> None:
    """Another measurement of the same part has production rows; this one has only development,
    so its own phases decide: show its development rows, say so."""
    dev_name, station = _unique()
    other_name = f"{dev_name}_other"
    part = f"PN-DEV-{uuid4().hex[:6]}"
    _ingest([_vec(0, 5.0, 1.0, 4.0, name=dev_name)], part, _DAY1, station, phase="development")
    _ingest([_vec(0, 5.0, 1.0, 4.0, name=other_name)], part, _DAY1, station, phase="production")
    data = page._fetch_view(_DATA_DIR, _isolated_state(dev_name, station))
    assert data.development == "only"
    assert sum(r.row_count for r in data.rows) == 1


def test_a_run_with_no_phase_hides_development_and_is_still_drawn() -> None:
    name, station = _unique()
    _ingest([_vec(0, 5.0, 1.0, 4.0, name=name)], "PN-X", _DAY1, station, phase=None)
    _ingest([_vec(0, 5.0, 1.0, 4.5, name=name)], "PN-X", _DAY1, station, phase="development")
    data = page._fetch_view(_DATA_DIR, _isolated_state(name, station))
    assert data.development == "hidden"
    assert [r.test_phase for r in data.rows] == [None]  # the unphased run stays, development goes
    assert data.request.test_phase is None  # no allow-list: nothing the page did not know is lost
    everything = page._fetch_view(_DATA_DIR, _isolated_state(name, station, phases=["all"]))
    assert everything.development == "none" and sum(r.row_count for r in everything.rows) == 2


# ---------------------------------------------------------------------------
# Shared Y across facet panels; one window
# ---------------------------------------------------------------------------


def test_facet_panels_share_one_y_range(explore_part: str) -> None:
    data = _view(explore_part)
    plan = build_parametric_plan(
        _cells(data), data.sets, x_input="vin", facet_by="load", group_by=None, y_name="v"
    )
    option = build_option(plan)
    assert plan.panels == ["1.0", "2.0"]  # exact keys; the titles carry the labels
    assert len(option["grid"]) == 2 == len(option["yAxis"])
    assert option["yAxis"][0]["min"] == option["yAxis"][1]["min"]
    assert option["yAxis"][0]["max"] == option["yAxis"][1]["max"]
    assert [t["text"] for t in option["title"]] == ["load = 1", "load = 2"]


def test_an_end_worked_out_from_the_data_has_no_label(explore_part: str) -> None:
    """A padded range ends on numbers such as 3.1073973343483576, which would be written
    with every digit beside the round labels between them (#414)."""
    data = _view(explore_part)
    plan = build_parametric_plan(
        _cells(data), data.sets, x_input="vin", facet_by="load", group_by=None, y_name="v"
    )
    option = build_option(plan)
    for axis in [*option["xAxis"], *option["yAxis"]]:
        assert axis["min"] < axis["max"]
        assert axis["axisLabel"] == {"showMinLabel": False, "showMaxLabel": False}


def test_the_window_defaults_to_ninety_days() -> None:
    today = date(2026, 11, 20)
    assert page.window_of(ExploreState(), today) == ("2026-08-22", None)
    assert page.window_of(ExploreState(since="2026-01-01", until="2026-02-01"), today) == (
        "2026-01-01",
        "2026-02-01",
    )
    assert DEFAULT_WINDOW_DAYS == 90


def test_parse_input_set_reads_typed_values() -> None:
    row = InputSetsCatalogRow(
        step_path="s",
        measurement_name="m",
        input_set_code="abc",
        input_set=(
            '[{"name":"vin","uut_pin":null,"value_type":"float","value_float":5.0,'
            '"unit":"V"},{"name":"mode","uut_pin":"P1","value_type":"scalar:text",'
            '"value_str":"fast"}]'
        ),
    )
    info = parse_input_set(row)
    assert info.values == {"vin": 5.0, "mode · P1": "fast"} and info.units["vin"] == "V"


# ---------------------------------------------------------------------------
# URL state round trip
# ---------------------------------------------------------------------------


def test_url_state_round_trips() -> None:
    state = ExploreState(
        step_path="sum/step",
        measurement_name="v_out",
        uut_pin="OUT1",
        part="PN-1",
        station_hostname="bench-a",
        phases=["production", "validation"],
        since="2026-09-01",
        until="2026-09-30",
        include_retried=True,
        outcomes=["failed"],
        preset="multivari",
        x="vin",
        facet="load",
        group_by="station",
        connect="means",
        selection={"load": ["1.0", "2.0"], "vin": ["5.0"]},
    )
    params = state_to_params(state)
    assert params["where"] == ["load=1.0", "load=2.0", "vin=5.0"]
    assert params["phase"] == ["production", "validation"]
    assert (
        state_from_query({k: v if isinstance(v, list) else [v] for k, v in params.items()}) == state
    )
    # defaults stay out of the URL
    assert state_to_params(ExploreState(step_path="s", measurement_name="m")) == {
        "step": "s",
        "measurement": "m",
    }


def test_url_state_is_mirrored_with_history_replace_state(monkeypatch: pytest.MonkeyPatch) -> None:
    from testerkit.ui.shared import components

    sent: list[str] = []
    monkeypatch.setattr(components.ui, "run_javascript", lambda js: sent.append(js))
    state = ExploreState(step_path="sum/step", measurement_name="v_out", preset="trend")
    components.push_url_state("/explore", state_to_params(state))
    assert len(sent) == 1
    assert sent[0].startswith("history.replaceState(null, '', ")
    assert "/explore?step=sum/step&measurement=v_out&preset=trend" in sent[0]


# ---------------------------------------------------------------------------
# The drill-down returns exactly a cell's rows (a "(none)" group too)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("group_by", ["part", "phase"])
def test_the_drill_for_a_none_group_returns_exactly_the_cells_rows(group_by: str) -> None:
    name, station = _unique()
    _ingest([_vec(0, 5.0, 1.0, 4.0, name=name)], None, _DAY1, station, phase=None)
    _ingest([_vec(0, 5.0, 1.0, 4.5, name=name)], "PN-REAL", _DAY1, station, phase="production")
    state = _isolated_state(name, station, group_by=group_by)
    data = page._fetch_view(_DATA_DIR, state)
    cells = merge_cells(data.rows, group_by=group_by)
    column = model.GROUP_COLUMNS[group_by]
    assert {c.group for c in cells} == {"(none)", "PN-REAL" if group_by == "part" else "production"}
    for cell in cells:
        rows = page.fetch_cell_rows(_DATA_DIR, data, state, cell, day=None, include=[])
        assert not isinstance(rows, str)
        assert len(rows) == cell.stats.row_count  # not every group's rows under one heading
        assert {getattr(r, column) or "(none)" for r in rows} == {cell.group}


# ---------------------------------------------------------------------------
# The Outcome filter reaches every fold
# ---------------------------------------------------------------------------


def test_the_outcome_filter_reaches_the_day_rows_and_the_drill(explore_part: str) -> None:
    state = _state(explore_part, outcomes=["failed"])
    data = _view(explore_part)
    days = model.keep_outcomes(page.fetch_day_rows(_DATA_DIR, data), state.outcomes)
    assert days and {d.measurement_outcome for d in days} == {"failed"}
    failed_cells = merge_cells(model.keep_outcomes(data.rows, ["failed"]))
    cell = failed_cells[0]
    trend = [
        c
        for c in merge_cells(days, by_day=True, codes={cell.code})
        if (c.limit_low, c.limit_high) == (cell.limit_low, cell.limit_high)
    ]
    assert sum(c.stats.n for c in trend) == cell.stats.n  # the trend adds up to the cell
    rows = page.fetch_cell_rows(_DATA_DIR, data, state, cell, day=None, include=[])
    assert not isinstance(rows, str) and {r.measurement_outcome for r in rows} == {"failed"}


# ---------------------------------------------------------------------------
# Drawing: true X, small jitter, Connect passes through the drawn points
# ---------------------------------------------------------------------------


def _grid(sizes: tuple[int, int, int]) -> tuple[dict[str, InputSetInfo], list[Cell]]:
    sets: dict[str, InputSetInfo] = {}
    cells: list[Cell] = []
    for a in range(sizes[0]):
        for b in range(sizes[1]):
            for c in range(sizes[2]):
                code = f"{a}{b}{c}"
                sets[code] = InputSetInfo(
                    code, {"vin": 3.0 + a, "load": 1.0 + b, "temp": 20.0 * c}, {}
                )
                stats = StatsPart(
                    row_count=3, n=3, mean=4.0 + a, m2=0.5, vmin=3.5 + a, vmax=4.5 + a
                )
                cells.append(Cell(code, None, None, 3.0, 6.0, None, "V", stats, 0))
    return sets, cells


def _dx(series: list[dict]) -> list[float]:
    return [i["value"][9] for s in series if s["type"] == "custom" for i in s["data"]]


def test_conditions_keep_their_legend_order_and_colours_after_a_reload() -> None:
    sets, cells = _grid((3, 3, 3))
    for code, info in sets.items():
        info.values["load"] = (10, 0.5, 2)[int(code[1])]
        info.units["load"] = "A"
    expected = [f"load={load} A, temp={temp}" for load in (0.5, 2, 10) for temp in (0, 20, 40)]
    for rows in (cells, cells[::-1]):
        plan = build_parametric_plan(
            rows, sets, x_input="vin", facet_by=None, group_by=None, y_name="v"
        )
        option = build_option(plan)
        # The ninth entry repeats a colour, so it carries its own dashed style.
        legend = [e if isinstance(e, str) else e["name"] for e in option["legend"]["data"]]
        assert legend == expected
        assert [(s["name"], s["itemStyle"]["color"]) for s in option["series"]] == [
            (label, _PALETTE[i % len(_PALETTE)]) for i, label in enumerate(expected)
        ]
        for series in option["series"]:
            for item in series["data"]:
                assert plan.cells[item["cell"]].color_key == series["name"]


def test_panels_share_the_legend_order_even_when_their_first_values_differ() -> None:
    sets, cells = _grid((1, 3, 2))
    for code, info in sets.items():
        info.values["load"] = (None, "off", 2)[int(code[1])]
    # The first panel lacks the numeric load, which still comes first in the shared legend.
    rows = [c for c in cells if c.code != "020"]
    plan = build_parametric_plan(
        rows, sets, x_input="vin", facet_by="temp", group_by=None, y_name="v"
    )
    option = build_option(plan)
    labels = ["load=2", "load=off", f"load={model.NO_VALUE}"]
    assert option["legend"]["data"] == labels
    for series in option["series"]:
        assert series["itemStyle"]["color"] == _PALETTE[labels.index(series["name"])]


def test_cells_sit_at_their_x_and_the_jitter_counts_only_the_panels_own_series() -> None:
    sets, cells = _grid((3, 3, 3))

    def plan(some: list[Cell], facet_by: str | None):
        return build_parametric_plan(
            some, sets, x_input="vin", facet_by=facet_by, group_by=None, y_name="v"
        )

    flat = build_option(plan(cells, None))
    xs = {i["value"][0] for s in flat["series"] for i in s["data"]}
    assert xs == {3.0, 4.0, 5.0}  # every cell is drawn at its own input value
    assert max(abs(d) for d in _dx(flat["series"])) <= 24  # nine series share an X: a small spread
    faceted = build_option(plan(cells, "temp"))
    assert max(abs(d) for d in _dx(faceted["series"])) <= 10  # three series per panel and X
    one = build_option(plan(cells[:1], None))
    assert _dx(one["series"]) == [0]  # a lone cell is not moved


def test_connect_lines_pass_through_the_drawn_points() -> None:
    sets, cells = _grid((3, 3, 1))
    plan = build_parametric_plan(
        cells, sets, x_input="vin", facet_by=None, group_by=None, y_name="v", connect="means"
    )
    option = build_option(plan)
    assert set(_dx(option["series"])) == {0}  # no sideways shift when a line joins the cells
    line = next(s for s in option["series"] if s["type"] == "line")
    drawn = {
        (i["value"][0], i["value"][1])
        for s in option["series"]
        if s["type"] == "custom"
        for i in s["data"]
    }
    assert line["data"] and all((x, y) in drawn for x, y in line["data"])


def test_a_ninth_series_repeats_the_first_colour_as_a_dashed_outline() -> None:
    sets, cells = _grid((3, 3, 3))
    plan = build_parametric_plan(
        cells, sets, x_input="vin", facet_by=None, group_by=None, y_name="v", connect="means"
    )
    option = build_option(plan)
    marks = [s for s in option["series"] if s["type"] == "custom"]
    assert marks[8]["itemStyle"] == marks[0]["itemStyle"]
    assert [{i["value"][11] for i in s["data"]} for s in marks] == [{0}] * 8 + [{1}]
    lines = [s["lineStyle"]["type"] for s in option["series"] if s["type"] == "line"]
    assert lines == ["solid"] * 8 + ["dashed"]
    *plain, ninth = option["legend"]["data"]
    assert plain == [s["name"] for s in marks[:8]]
    assert ninth["name"] == marks[8]["name"] and ninth["itemStyle"]["borderType"] == "dashed"


def test_a_cell_whose_input_has_no_value_is_skipped_not_fatal() -> None:
    sets, cells = _grid((2, 1, 1))
    sets["000"] = InputSetInfo("000", {"vin": None, "load": 1.0, "temp": 0.0}, {})
    plan = build_parametric_plan(
        cells, sets, x_input="vin", facet_by=None, group_by=None, y_name="v"
    )
    assert len(plan.cells) == 1 and plan.cells[0].cell.code == "100"


# ---------------------------------------------------------------------------
# Input values are compared exactly
# ---------------------------------------------------------------------------


def _set(code: str, **values) -> InputSetInfo:
    return InputSetInfo(code=code, values=values, units={})


def test_values_that_differ_beyond_six_digits_stay_distinct() -> None:
    sets = [_set("a", freq=1_000_000.0), _set("b", freq=1_000_001.0)]
    assert model.varying_inputs(sets) == ["freq"]
    options = model.value_options(sets, "freq")
    assert len(options) == 2 and len(set(options.values())) == 2  # the labels differ too
    chosen = model.value_key(1_000_000.0)
    assert [s.code for s in model.apply_selection(sets, {"freq": [chosen]})] == ["a"]


def test_an_int_and_a_float_of_the_same_size_are_different_values() -> None:
    sets = [_set("a", n=5), _set("b", n=5.0)]
    assert model.varying_inputs(sets) == ["n"]
    assert model.value_key(5) != model.value_key(5.0)
    assert [s.code for s in model.apply_selection(sets, {"n": [model.value_key(5)]})] == ["a"]


def test_sets_with_no_shared_varying_input_can_still_draw_their_trends() -> None:
    sets = [_set("a", x=1.0), _set("b", y=2.0)]
    assert model.varying_inputs(sets) == []
    assert trend_prompt(sets, {}, []) is None  # nothing to choose, so nothing blocks the trend
    reason = preset_availability([], 1, 2)["conditions"]
    assert reason is not None and "2 input sets" in reason


# ---------------------------------------------------------------------------
# Trend defaults to pass/fail colouring; the drill-down groups like the chart
# ---------------------------------------------------------------------------


def test_trend_colours_by_outcome_unless_a_group_is_chosen() -> None:
    assert model.effective_group("trend", "") == "outcome"
    assert model.effective_group("trend", "station") == "station"
    assert model.effective_group("conditions", "") is None
    assert model.effective_group("conditions", "part") == "part"
    assert model.effective_group("stations", "part") == "station"


def test_a_cell_is_found_again_after_a_reload_by_its_identity() -> None:
    stats = StatsPart(row_count=1, n=1, mean=1.0, m2=0.0, vmin=1.0, vmax=1.0)
    old = Cell("c1", "bench-a", None, 3.0, 6.0, None, "V", stats, 0)
    fresh = Cell("c1", "bench-a", None, 3.0, 6.0, None, "V", stats, 1)
    other = Cell("c2", "bench-a", None, 3.0, 6.0, None, "V", stats, 0)
    assert model.rematch_cell([other, fresh], old) is fresh
    assert model.rematch_cell([other], old) is None
    assert model.rematch_cell([other], None) is None


def test_overlay_day_cells_follow_the_selected_cells(explore_part: str) -> None:
    data = _view(explore_part)
    days = page.fetch_day_rows(_DATA_DIR, data)
    cells = worst_first(_cells(data))
    one = model.overlay_day_cells(days, None, cells[:1])
    two = model.overlay_day_cells(days, None, cells[:2])
    assert {c.code for c in one} == {cells[0].code}
    assert {c.code for c in two} == {cells[0].code, cells[1].code}
    assert all(c.day is not None for c in two)
    plan = build_trend_plan(two, data.sets, group_by=None, y_name="v", color_by_series=True)
    colors = {d.color_key for d in plan.cells}
    assert len(colors) == 2  # each selected combination has its own colour


# ---------------------------------------------------------------------------
# Wrong-cause empty states, the picker, the remembered phase
# ---------------------------------------------------------------------------


def test_chosen_values_that_match_no_input_set_name_that_cause() -> None:
    prompt = model.no_match_prompt({"vin": ["99.0"]})
    assert "No input set" in prompt.title and "vin = 99.0" in prompt.message
    assert "Conditions" in prompt.message  # the next step


def test_identity_rows_narrow_on_the_page_by_part_and_station() -> None:
    def row(
        name: str, part: str, station: str, definition: str | None = None
    ) -> MeasurementCombinationsCatalogRow:
        return MeasurementCombinationsCatalogRow(
            step_path="s",
            measurement_name=name,
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
        )

    rows = [row("a", "P1", "s1"), row("b", "P2", "s1"), row("c", "P1", "s2", "d1")]
    assert [r.measurement_name for r in page.identity_rows_for(rows, "P1", "", "")] == ["a", "c"]
    assert [r.measurement_name for r in page.identity_rows_for(rows, "P1", "s2", "")] == ["c"]
    assert [r.measurement_name for r in page.identity_rows_for(rows, "", "", "d1")] == ["c"]
    assert page.identity_rows_for(rows, "", "", "") == rows


def test_remembered_phases_survive_bad_storage() -> None:
    assert model.phases_from_storage('["validation", "production"]') == ["validation", "production"]
    for bad in (None, "", "not json", '{"a": 1}', "[1, 2]", '["a", 3]'):
        assert model.phases_from_storage(bad) == []
    assert model.phases_to_storage(["validation"]) == '["validation"]'


# ---------------------------------------------------------------------------
# The page itself, in a simulated browser
# ---------------------------------------------------------------------------


def _table(user: User) -> ui.table:
    return next(iter(user.find(kind=ui.table).elements))


def _chart_options(user: User) -> list[dict]:
    return [e.options for e in user.find(kind=ui.echart).elements]


async def _chart_where(user: User, check, timeout: float = 60.0) -> dict:
    """The first drawn chart that passes ``check``, waiting for the page to redraw.

    A fixed sleep raced the render when the suite was busy; this waits for the chart itself.
    """
    deadline = asyncio.get_running_loop().time() + timeout
    seen: list[dict] = []
    while True:
        try:
            seen = [o for o in _chart_options(user) if o.get("series")]
        except AssertionError:
            seen = []
        for option in seen:
            if check(option):
                return option
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"no chart passed the check within {timeout}s; drawn: {seen}")
        await asyncio.sleep(0.1)


async def test_page_draws_cells_and_a_numerically_sortable_table(
    explore_user: User, explore_part: str
) -> None:
    await explore_user.open(_explore_url(explore_part))
    await _see(explore_user, "4 cells, worst first")
    cell_chart = next(o for o in _chart_options(explore_user) if o["series"])
    assert {s["type"] for s in cell_chart["series"]} == {"custom"}
    rows = _table(explore_user).rows
    assert len(rows) == 4
    for row in rows:  # numbers, not "1,234" text: the browser sorts them as numbers
        for column in ("n", "mean", "std", "vmin", "vmax", "failed", "margin"):
            assert row[column] is None or isinstance(row[column], int | float), (column, row)
    columns = {c["name"]: c for c in _table(explore_user).columns}
    assert "V" in columns["margin"]["label"]  # the unit moves to the header


async def test_trend_colours_pass_and_fail_and_keeps_to_the_outcome_filter(
    explore_user: User, explore_part: str
) -> None:
    trend = {"preset": "trend", "where": "vin=5.0&where=load=1.0"}
    await explore_user.open(_explore_url(explore_part, **trend))
    # pass/fail colouring by default
    await _chart_where(explore_user, lambda o: set(o["legend"]["data"]) == {"passed", "failed"})
    await explore_user.open(_explore_url(explore_part, outcome="failed", **trend))
    option = await _chart_where(explore_user, lambda o: set(o["legend"]["data"]) == {"failed"})
    items = [i for s in option["series"] for i in s["data"]]
    assert len(items) == 1


async def test_picker_is_narrowed_by_the_part_on_first_load(
    explore_user: User, explore_part: str
) -> None:
    await explore_user.open(_explore_url(explore_part))
    await _see(explore_user, "4 cells, worst first")
    picker = next(
        e
        for e in explore_user.find(kind=ui.select).elements
        if e.props.get("label") == "Measurement"
    )
    options = picker.options
    labels = list(options.values()) if isinstance(options, dict) else list(options)
    assert labels == ["v_out · OUT1"]  # this part's measurement only


async def test_values_matching_no_input_set_get_their_own_empty_state(
    explore_user: User, explore_part: str
) -> None:
    await explore_user.open(_explore_url(explore_part, where="vin=99.0"))
    await _see(explore_user, "No input set has those values")


async def test_a_development_only_measurement_shows_its_rows_and_the_note() -> None:
    name, station = _unique()
    part = f"PN-DEV-{uuid4().hex[:6]}"
    _ingest([_vec(0, 5.0, 1.0, 4.0, name=name)], part, _DAY1, station, phase="development")
    _ingest([_vec(0, 5.0, 1.0, 4.0, name=f"{name}_p")], part, _DAY1, station, phase="production")
    main = Path(__file__).parent / "explore_page_main.py"
    async with user_simulation(main_file=main) as user:
        user.javascript_rules[re.compile(r".*getItem.*", re.S)] = lambda _: None
        url = _explore_url(part=None, measurement=name, station=station)
        await user.open(url)
        await _see(user, "Showing development runs. None are production or validation yet.")
        await _see(user, "1 cells, worst first")


async def test_the_phase_choice_is_remembered_in_the_browser_and_the_url_wins(
    explore_user: User, explore_part: str
) -> None:
    # The page offers, and restores, only phases that occur in the saved runs.
    _ingest([_vec(0, 3.3, 1.0, 3.4)], explore_part, _DAY1, "bench-a", phase="validation")
    sent: list[str] = []

    def remember(match: re.Match) -> None:
        sent.append(match.string)

    explore_user.javascript_rules[re.compile(r".*testerkit\.explore\.phases.*getItem.*", re.S)] = (
        lambda _: '["validation"]'
    )
    explore_user.javascript_rules[re.compile(r".*testerkit\.explore\.phases.*setItem.*", re.S)] = (
        remember
    )

    def phase_select() -> ui.select:
        return next(
            e for e in explore_user.find(kind=ui.select).elements if e.props.get("label") == "Phase"
        )

    await explore_user.open(_explore_url(explore_part))
    await _until(lambda: phase_select().value == ["validation"], "the stored phase is restored")
    phase_select().set_value(["production"])
    await _until(lambda: any("production" in s for s in sent), "the new choice is stored")
    await explore_user.open(_explore_url(explore_part, phase="all"))
    await _until(lambda: phase_select().value == ["all"], "the phase in the URL wins")


async def test_page_reads_once_on_load_and_a_refresh_keeps_the_open_drill_down(
    explore_user: User, explore_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[int] = []
    subscriptions: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    live = sys.modules["testerkit.ui.pages.explore"]  # the simulation re-imports the page
    real = live._fetch_view
    monkeypatch.setattr(live, "_fetch_view", lambda *a, **k: reads.append(1) or real(*a, **k))
    # The page's run.ended subscription is stubbed: the project's event store is shared by
    # every test worker, so a foreign run.ended could redraw this page mid-test.
    monkeypatch.setattr(
        live,
        "subscribe_with_refresh",
        lambda *a, **k: subscriptions.append((a, k)) or (lambda: None),
    )
    await explore_user.open(_explore_url(explore_part))
    await _see(explore_user, "4 cells, worst first")
    # no replayed run.materialized event renders the page a second time
    assert len(subscriptions) == 1
    assert subscriptions[0][0][1] == ["run.materialized"]
    assert subscriptions[0][1]["replay"] == "none"
    assert "drawn_at" not in subscriptions[0][1]
    before = len(reads)
    assert before == 1
    table = _table(explore_user)
    await _fire(table, "rowClick", [{}, table.rows[0], 0])
    await _see(explore_user, marker="explore-detail")
    explore_user.find("Refresh").click()
    await _until(lambda: len(reads) == before + 1, "the refresh reads once more")
    await _see(explore_user, marker="explore-detail")  # the finished run did not close it


async def test_selected_rows_overlay_their_trends(explore_user: User, explore_part: str) -> None:
    await explore_user.open(_explore_url(explore_part))
    await _see(explore_user, "4 cells, worst first")
    table = _table(explore_user)
    await _fire(table, "selection", {"rows": table.rows[:2], "added": True, "keys": []})
    await _see(explore_user, marker="explore-overlay")
    overlay = await _chart_where(explore_user, lambda o: o["xAxis"][0]["type"] == "time")
    assert len({s["name"] for s in overlay["series"]}) == 2


async def test_more_ticked_rows_than_colours_are_capped_with_a_note(
    explore_user: User, explore_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = sys.modules["testerkit.ui.pages.explore"]  # the simulation re-imports the page
    monkeypatch.setattr(live, "OVERLAY_LIMIT", 1)
    await explore_user.open(_explore_url(explore_part))
    await _see(explore_user, "4 cells, worst first")
    table = _table(explore_user)
    await _fire(table, "selection", {"rows": table.rows[:2], "added": True, "keys": []})
    await _see(explore_user, marker="explore-overlay-cap")
    overlay = await _chart_where(explore_user, lambda o: o["xAxis"][0]["type"] == "time")
    assert len({s["name"] for s in overlay["series"]}) == 1


def test_the_overlay_limit_is_the_palette_size() -> None:
    assert model.OVERLAY_LIMIT == len(_PALETTE)


def test_jitter_is_scaled_in_the_renderer_to_the_gap_to_the_next_x() -> None:
    sets, cells = _grid((3, 3, 3))
    plan = build_parametric_plan(
        cells, sets, x_input="vin", facet_by=None, group_by=None, y_name="v"
    )
    option = build_option(plan)
    custom = [s for s in option["series"] if s["type"] == "custom"]
    assert all(i["value"][10] == 1.0 for s in custom for i in s["data"])  # vin steps by 1
    assert "api.size([gap, 0])" in custom[0][":renderItem"]
    assert "dx * Math.min(1, reach /" in custom[0][":renderItem"]


async def test_a_click_in_the_selection_cell_does_not_open_the_row(
    explore_user: User, explore_part: str
) -> None:
    await explore_user.open(_explore_url(explore_part))
    await _see(explore_user, "4 cells, worst first")
    listeners = [
        listener
        for listener in _table(explore_user)._event_listeners.values()
        if listener.type == "rowClick"
    ]
    assert listeners
    assert all("q-table--col-auto-width" in (listener.js_handler or "") for listener in listeners)


async def _fire(element, event_type: str, args) -> None:
    """Deliver a browser event to an element's own handlers."""
    for listener in list(element._event_listeners.values()):
        if listener.type == event_type:
            handle_event(
                listener.handler,
                GenericEventArguments(sender=element, client=element.client, args=args),
            )
    await asyncio.sleep(0.3)


def test_retried_url_flag_is_on_only_for_its_written_value() -> None:
    assert model.state_from_query({"retried": ["1"]}).include_retried is True
    assert model.state_from_query({"retried": ["0"]}).include_retried is False
    assert model.state_from_query({}).include_retried is False


async def test_a_slashed_since_date_is_stored_and_pushed_as_the_parsed_day(
    explore_user: User, explore_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = sys.modules["testerkit.ui.pages.explore"]  # the simulation re-imports the page
    pushed: list[dict] = []
    real_push = live.push_url_state
    monkeypatch.setattr(
        live,
        "push_url_state",
        lambda path, params: (pushed.append(params), real_push(path, params)),
    )
    await explore_user.open(_explore_url(explore_part))
    await _see(explore_user, "4 cells, worst first")
    since = next(
        e for e in explore_user.find(kind=ui.input).elements if e.props.get("label") == "Since"
    )
    await _fire(since, "update:modelValue", "2026/01/05")
    await _until(
        lambda: pushed and pushed[-1]["since"] == "2026-01-05", "the since filter reaches the URL"
    )
    await _see(explore_user, "4 cells, worst first")  # the view reloaded without error
    assert pushed and pushed[-1]["since"] == "2026-01-05"
