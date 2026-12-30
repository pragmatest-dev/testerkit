"""Pure model behind the Measurements page (``/explore``): no UI, no queries.

The page reads cells (summary statistics per input set) through the Query API; everything it
decides about them lives here so it can be tested without a browser: parsing an input set,
which inputs vary, which presets apply, merging cells by the chosen grouping, the margin and
worst-first order, the "narrow by" prompt, and the URL round trip.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from testerkit.data._json_numbers import plain_json
from testerkit.data.backends._row_helpers import int_value, is_json_kind
from testerkit.data.read_models import (
    InputSetCell,
    InputSetsCatalogRow,
    MeasurementDaySummaryRow,
    StatsPart,
    merge_stats,
)
from testerkit.data.run_counts import run_counts

# A chart draws at most this many cells; past it the page asks the viewer to narrow (D26,
# measured in the D28 P0 gate: about 0.14 s to draw).
CELL_LIMIT = 5000
# A calendar trend draws one trend per input set left in the selection; past this many the
# page asks the viewer to narrow (docs/48, 2026-11-16: about ten trends).
TREND_LIMIT = 10
# The overlay of ticked table rows draws at most this many cells: one per chart palette colour.
OVERLAY_LIMIT = 8
# The window every preset shares opens on the last 90 days (D7).
DEFAULT_WINDOW_DAYS = 90

Preset = Literal["conditions", "multivari", "trend", "stations"]
PRESETS: tuple[Preset, ...] = ("conditions", "multivari", "trend", "stations")
PRESET_LABELS: dict[str, str] = {
    "conditions": "Conditions",
    "multivari": "Multi-vari",
    "trend": "Trend",
    "stations": "Stations",
}
GROUP_BY_LABELS: dict[str, str] = {
    "station": "Station",
    "part": "Part",
    "outcome": "Outcome",
    "phase": "Phase",
}
CONNECT_LABELS: dict[str, str] = {
    "envelope": "Envelope band",
    "means": "Line through means",
}

NO_VALUE = "(none)"


# ---------------------------------------------------------------------------
# Input sets
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InputSetInfo:
    """One input set: its code and its inputs by name (a pinned input is ``name · pin``)."""

    code: str
    values: dict[str, Any]
    units: dict[str, str | None]


def _entry_value(entry: dict[str, Any]) -> Any:
    """The value of one input entry, picked by its ``value_type`` the way the projection does."""
    vtype = entry.get("value_type") or ""
    if is_json_kind(vtype):
        text = entry.get("value_json")
        return None if text is None else plain_json(text)
    if vtype == "bool":
        return entry.get("value_bool")
    if vtype == "int":
        return int_value(entry.get("value_int"), entry.get("value_str"))
    if vtype == "float":
        value = entry.get("value_float")
        return None if value is None else float(value)  # NaN and infinity are words here
    if vtype == "datetime":
        return entry.get("value_datetime")
    return entry.get("value_str")


def parse_input_set(row: InputSetsCatalogRow) -> InputSetInfo:
    """Read a catalog row's canonical set (a JSON list of input entries)."""
    entries = json.loads(row.input_set) if row.input_set else []
    values: dict[str, Any] = {}
    units: dict[str, str | None] = {}
    for entry in entries:
        name = str(entry.get("name"))
        if entry.get("uut_pin"):
            name = f"{name} · {entry['uut_pin']}"
        values[name] = _entry_value(entry)
        units[name] = entry.get("unit")
    return InputSetInfo(code=row.input_set_code, values=values, units=units)


def format_value(value: Any, unit: str | None = None) -> str:
    """An input value as text: numbers in short form, then the unit."""
    if value is None:
        return NO_VALUE
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, int) and abs(value) > 2**53:
        text = str(value)  # in full: the short form would make two of them read the same
    elif isinstance(value, int | float):
        text = f"{value:g}"
    else:
        text = str(value)
    return f"{text} {unit}" if unit else text


def value_key(value: Any) -> str:
    """An input value's exact identity as text, for comparing, choosing and the URL. Numbers
    keep every digit (``repr``), so 1000000.0 and 1000001.0 differ and an int ``5`` differs
    from a float ``5.0``. :func:`format_value` is the short form for labels only."""
    if value is None:
        return NO_VALUE
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def set_label(info: InputSetInfo, only: Iterable[str] | None = None) -> str:
    """``vin=5 V, load=1 A`` for the inputs named in ``only`` (all of them by default)."""
    names = [n for n in sorted(info.values) if only is None or n in set(only)]
    return ", ".join(f"{n}={format_value(info.values[n], info.units.get(n))}" for n in names) or (
        "(no inputs)"
    )


def is_numeric(sets: Sequence[InputSetInfo], name: str) -> bool:
    """Whether every value of input ``name`` across the sets is a number (not a bool) that a
    chart axis can hold."""
    seen = [s.values[name] for s in sets if name in s.values and s.values[name] is not None]
    return bool(seen) and all(
        isinstance(v, int | float)
        and not isinstance(v, bool)
        and not (isinstance(v, int) and abs(v) > sys.float_info.max)
        for v in seen
    )


def varying_inputs(sets: Sequence[InputSetInfo]) -> list[str]:
    """The inputs that take more than one value across the sets, by name."""
    seen: dict[str, set[str]] = {}
    for s in sets:
        for name, value in s.values.items():
            seen.setdefault(name, set()).add(value_key(value))
    return sorted(name for name, values in seen.items() if len(values) > 1)


def value_options(sets: Sequence[InputSetInfo], name: str) -> dict[str, str]:
    """The distinct values of input ``name`` as ``{exact key: label}``, numbers in numeric
    order. Two values whose short labels coincide are labelled by their exact keys."""
    distinct = {value_key(s.values[name]): s.values[name] for s in sets if name in s.values}
    numeric = is_numeric(sets, name)

    def order(item: tuple[str, Any]) -> tuple:
        value = item[1]
        return (value is None, value if numeric and value is not None else str(value))

    ordered = sorted(distinct.items(), key=order)
    labels = [format_value(v) for _, v in ordered]
    return {
        key: label if labels.count(label) == 1 else key
        for (key, _), label in zip(ordered, labels, strict=True)
    }


Selection = dict[str, list[str]]


def apply_selection(sets: Sequence[InputSetInfo], selection: Selection) -> list[InputSetInfo]:
    """The sets whose input values match every chosen value key (values of one input are
    OR-ed)."""
    kept = []
    for s in sets:
        if all(
            name not in s.values or value_key(s.values[name]) in chosen
            for name, chosen in selection.items()
            if chosen
        ):
            kept.append(s)
    return kept


def selected_inputs(selection: Selection) -> list[str]:
    """The inputs with at least one chosen value."""
    return sorted(name for name, chosen in selection.items() if chosen)


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------


def preset_availability(
    varying: Sequence[str], station_count: int, set_count: int
) -> dict[str, str | None]:
    """For each preset, ``None`` when it applies, else why it is dimmed."""
    reasons: dict[str, str | None] = dict.fromkeys(PRESETS)
    if not varying:
        reasons["conditions"] = (
            "Only one input set: nothing varies to compare."
            if set_count < 2
            else f"No input varies across the {set_count} input sets, so none can sit on X."
        )
    if len(varying) < 3:
        reasons["multivari"] = (
            f"Needs three varying inputs (an X, a panel and a colour); {len(varying)} vary."
        )
    if station_count < 2:
        reasons["stations"] = "Only one station recorded this measurement in the window."
    if set_count == 0:
        reasons["trend"] = "No input sets in the window."
    return reasons


def default_preset(varying: Sequence[str]) -> Preset:
    """Conditions when the input set varies in the data in view; its calendar trend when only
    one set exists."""
    return "conditions" if varying else "trend"


def resolve_preset(
    requested: str | None, varying: Sequence[str], availability: dict[str, str | None]
) -> Preset:
    """The preset to draw: the requested one when it applies, else the default."""
    if requested in PRESETS and availability.get(requested) is None:
        return requested  # type: ignore[return-value]
    return default_preset(varying)


def default_x(varying: Sequence[str]) -> str | None:
    """The first varying input by name."""
    return varying[0] if varying else None


# ---------------------------------------------------------------------------
# Cells
# ---------------------------------------------------------------------------


@dataclass
class Cell:
    """One drawn cell: an input set, optionally one group and one day, one limit set."""

    code: str
    group: str | None
    day: date | None
    limit_low: float | None
    limit_high: float | None
    limit_comparator: str | None
    unit: str | None
    stats: StatsPart
    failures: int

    @property
    def mean(self) -> float | None:
        return self.stats.mean

    @property
    def std(self) -> float | None:
        n = self.stats.n
        if n < 2 or self.stats.m2 is None:
            return 0.0 if n == 1 else None
        return math.sqrt(max(self.stats.m2, 0.0) / (n - 1))

    @property
    def identity(self) -> tuple:
        """What makes the cell the same cell on every day and after a reload: its input set,
        group and limit set."""
        return (self.code, self.group, self.limit_low, self.limit_high, self.limit_comparator)

    @property
    def key(self) -> str:
        return "|".join(
            str(p)
            for p in (
                self.code,
                self.group,
                self.day,
                self.limit_low,
                self.limit_high,
                self.limit_comparator,
            )
        )


# The column each Group by value reads, on cells, day rows and raw rows alike.
GROUP_COLUMNS: dict[str, str] = {
    "station": "station_hostname",
    "part": "uut_part_number",
    "outcome": "measurement_outcome",
    "phase": "test_phase",
}


def _group_value(row: Any, group_by: str | None) -> str | None:
    if group_by is None:
        return None
    return getattr(row, GROUP_COLUMNS[group_by]) or NO_VALUE


def effective_group(preset: str, group_by: str) -> str | None:
    """The grouping a preset draws: Stations splits by station; Trend colours pass/fail
    (group by outcome) unless a group is chosen (docs/48, 2026-11-17); otherwise the chosen
    group, if any. The chart and the drill-down both group this way."""
    if preset == "stations":
        return "station"
    if group_by:
        return group_by
    return "outcome" if preset == "trend" else None


def rematch_cell(cells: Iterable[Cell], previous: Cell | None) -> Cell | None:
    """The cell in ``cells`` that is ``previous`` again after a re-read, or ``None``."""
    if previous is None:
        return None
    return next((c for c in cells if c.identity == previous.identity), None)


def rows_of_group(rows: Iterable[Any], group_by: str | None, group: str | None) -> list[Any]:
    """The rows that belong to one group of a Group by. A ``(none)`` group is the rows whose
    column is null (or empty), so a cell's drill-down never takes in another group's rows."""
    if group_by is None or group is None:
        return list(rows)
    column = GROUP_COLUMNS[group_by]
    if group == NO_VALUE:
        return [r for r in rows if not getattr(r, column)]
    return [r for r in rows if getattr(r, column) == group]


def keep_outcomes(rows: Iterable[Any], outcomes: Sequence[str]) -> list[Any]:
    """The rows (cells, day rows or raw rows) whose measurement outcome is chosen; every row
    when none is chosen. Every fold on the page goes through this one predicate."""
    if not outcomes:
        return list(rows)
    return [r for r in rows if (r.measurement_outcome or "") in outcomes]


def overlay_day_cells(
    day_rows: Iterable[MeasurementDaySummaryRow],
    group_by: str | None,
    cells: Sequence[Cell],
) -> list[Cell]:
    """The per-day cells of the given cells: each one's days, exactly (same input set, group
    and limit set), for a calendar trend of one cell or several overlaid."""
    wanted = {c.identity for c in cells}
    codes = {c.code for c in cells}
    return [
        d
        for d in merge_cells(day_rows, group_by=group_by, by_day=True, codes=codes)
        if d.identity in wanted
    ]


def merge_cells(
    rows: Iterable[InputSetCell | MeasurementDaySummaryRow],
    *,
    group_by: str | None = None,
    by_day: bool = False,
    codes: set[str] | None = None,
) -> list[Cell]:
    """Merge summary rows into drawn cells, exactly (the stored statistics merge without
    loss). A cell is one input set and limit set, plus the chosen group and, for a trend, the
    day; part, station, phase, outcome and attempt not chosen as the group fold together.
    ``codes`` keeps only those input sets."""
    buckets: dict[tuple, list[InputSetCell | MeasurementDaySummaryRow]] = {}
    for r in rows:
        if codes is not None and r.input_set_code not in codes:
            continue
        day = r.day if isinstance(r, MeasurementDaySummaryRow) and by_day else None
        key = (
            r.input_set_code,
            _group_value(r, group_by),
            day,
            r.limit_low,
            r.limit_high,
            r.limit_comparator,
        )
        buckets.setdefault(key, []).append(r)
    cells = []
    for (code, group, day, low, high, comparator), parts in buckets.items():
        stats = merge_stats(
            [
                StatsPart(
                    row_count=p.row_count, n=p.n, mean=p.mean, m2=p.m2, vmin=p.vmin, vmax=p.vmax
                )
                for p in parts
            ]
        )
        cells.append(
            Cell(
                code=code,
                group=group,
                day=day,
                limit_low=low,
                limit_high=high,
                limit_comparator=comparator,
                unit=next((p.measurement_unit for p in parts if p.measurement_unit), None),
                stats=stats,
                failures=sum(p.row_count for p in parts if p.measurement_outcome == "failed"),
            )
        )
    return cells


def margin(cell: Cell) -> float | None:
    """Distance from the cell's nearest observed value to a limit, in the measurement's unit:
    ``min(vmin - low, high - vmax)`` over the limits it has. Negative when a value lies
    outside a limit. ``None`` when the cell has no limits or no values."""
    if cell.stats.vmin is None or cell.stats.vmax is None:
        return None
    gaps = []
    if cell.limit_low is not None:
        gaps.append(cell.stats.vmin - cell.limit_low)
    if cell.limit_high is not None:
        gaps.append(cell.limit_high - cell.stats.vmax)
    return min(gaps) if gaps else None


def worst_first(cells: Iterable[Cell]) -> list[Cell]:
    """Most failures first, then smallest margin (no limits last), then the input set."""

    def order(c: Cell) -> tuple:
        m = margin(c)
        return (-c.failures, m is None, m if m is not None else 0.0, c.code, c.group or "")

    return sorted(cells, key=order)


# ---------------------------------------------------------------------------
# Plans: what a view draws, or why it asks to narrow
# ---------------------------------------------------------------------------


@dataclass
class Prompt:
    """A real empty state: the cause, and for "narrow by" the values that would help."""

    title: str
    message: str
    # (input name, [(value key, value label, how many input sets that value leaves)])
    narrow_by: list[tuple[str, list[tuple[str, str, int]]]] = field(default_factory=list)


def narrow_by_options(
    sets_in_view: Sequence[InputSetInfo], selection: Selection, varying: Sequence[str]
) -> list[tuple[str, list[tuple[str, str, int]]]]:
    """For each varying input not yet chosen, its values with how many input sets choosing
    that value would leave (counted over the sets that match the current selection)."""
    remaining = apply_selection(sets_in_view, selection)
    out = []
    for name in varying:
        if selection.get(name):
            continue
        counts = [
            (key, label, len(apply_selection(remaining, {name: [key]})))
            for key, label in value_options(remaining, name).items()
        ]
        if counts:
            out.append((name, counts))
    return out


def trend_prompt(
    sets_in_view: Sequence[InputSetInfo], selection: Selection, varying: Sequence[str]
) -> Prompt | None:
    """The prompt a calendar trend shows instead of a partial chart, or ``None`` when it can
    draw: a trend needs at least one chosen input value (unless one input set exists, or no
    input varies so there is nothing to choose), and at most ``TREND_LIMIT`` input sets left."""
    left = apply_selection(sets_in_view, selection)
    if varying and len(sets_in_view) > 1 and not selected_inputs(selection):
        return Prompt(
            "Select a condition value to see trends",
            f"This measurement has {len(sets_in_view)} input sets, so a trend needs at least "
            "one input value chosen. Pick one below, or in the Conditions filter above.",
            narrow_by_options(sets_in_view, selection, varying),
        )
    if len(left) > TREND_LIMIT:
        return Prompt(
            "Narrow the selection to see trends",
            f"{len(left)} input sets are selected; a trend draws at most {TREND_LIMIT}. "
            "Choose more values to leave fewer.",
            narrow_by_options(sets_in_view, selection, varying),
        )
    return None


def facet_prompt(
    sets_in_view: Sequence[InputSetInfo],
    selection: Selection,
    varying: Sequence[str],
    facet_by: str,
) -> Prompt | None:
    """Faceting needs at least one chosen input value (docs/48, 2026-11-16)."""
    if not selected_inputs(selection):
        return Prompt(
            f"Select a condition value to facet by {facet_by}",
            "Panels by an input need at least one other input value chosen first. "
            "Pick one below, or in the Conditions filter above.",
            narrow_by_options(sets_in_view, selection, [v for v in varying if v != facet_by]),
        )
    return None


def no_match_prompt(selection: Selection) -> Prompt:
    """The empty state when the chosen input values match no input set at all."""
    chosen = "; ".join(
        f"{name} = {', '.join(values)}" for name, values in sorted(selection.items()) if values
    )
    return Prompt(
        "No input set has those values",
        f"No input set of this measurement has {chosen}. "
        "Clear or change a value in the Conditions filter above.",
    )


def cell_limit_prompt(
    cell_count: int,
    sets_in_view: Sequence[InputSetInfo],
    selection: Selection,
    varying: Sequence[str],
) -> Prompt | None:
    """Past ``CELL_LIMIT`` cells the chart asks to narrow instead of drawing a partial one."""
    if cell_count > CELL_LIMIT:
        return Prompt(
            "Too many cells to draw",
            f"{cell_count:,} cells match; the chart draws at most {CELL_LIMIT:,}. "
            "Narrow by one of the inputs below, or by part, station or window.",
            narrow_by_options(sets_in_view, selection, varying),
        )
    return None


# ---------------------------------------------------------------------------
# Development rule
# ---------------------------------------------------------------------------

DEVELOPMENT_HIDDEN_LABEL = "development hidden"
DEVELOPMENT_ONLY_NOTE = "Showing development runs. None are production or validation yet."
PHASE_ALL = "all"
DevelopmentView = Literal["hidden", "only", "none"]


def picked_phases(selected: Sequence[str]) -> list[str] | None:
    """The phases the reads are given: the viewer's picked phases, or ``None`` (no filter)
    when none is picked or ``all`` (the chip's value) is. The reads apply no default phase
    filter, so with none picked the page reads every phase and applies the rule itself."""
    if PHASE_ALL in selected:
        return None
    return list(selected) or None


def development_view(
    selected: Sequence[str], phases_in_view: Iterable[str | None]
) -> DevelopmentView:
    """The development rule (docs/48, 2026-11-17), decided from the phases of the cells being
    drawn (this measurement's own, under the page's filters). Not applied when the viewer
    picked a phase or ``all``. Otherwise: ``hidden`` when any cell has a phase other than
    development (a cell with no phase counts as another phase); ``only`` when every cell is
    development; ``none`` when there are no cells."""
    if selected:
        return "none"
    phases = set(phases_in_view)
    if not phases:
        return "none"
    return "hidden" if any(run_counts(phase, None) for phase in phases) else "only"


def drop_development(rows: Iterable[Any], view: DevelopmentView) -> list[Any]:
    """The rows to draw: development rows are dropped only when the rule hides them. A row
    with no phase stays."""
    if view != "hidden":
        return list(rows)
    return [r for r in rows if run_counts(r.test_phase, r.run_rehearsal)]


# ---------------------------------------------------------------------------
# Remembered phase choice (per viewer, in the browser)
# ---------------------------------------------------------------------------


def phases_from_storage(raw: object) -> list[str]:
    """The phase choice stored in the browser: a JSON list of text. Anything else (nothing
    stored, damaged text) is no choice."""
    if not isinstance(raw, str) or not raw:
        return []
    try:
        value = json.loads(raw)
    except ValueError:
        return []
    if isinstance(value, list) and all(isinstance(p, str) for p in value):
        return list(value)
    return []


def phases_to_storage(phases: Sequence[str]) -> str:
    return json.dumps(list(phases))


# ---------------------------------------------------------------------------
# URL state
# ---------------------------------------------------------------------------


@dataclass
class ExploreState:
    """The whole view; every field is mirrored into the URL."""

    step_path: str = ""
    step_target: str = ""  # tells tests of one name in different files apart
    measurement_name: str = ""
    characteristic: str | None = None
    uut_pin: str | None = None
    part: str = ""
    station: str = ""
    phases: list[str] = field(default_factory=list)
    since: str = ""
    until: str = ""
    include_retried: bool = False
    outcomes: list[str] = field(default_factory=list)
    preset: str = ""
    x: str = ""
    facet: str = ""
    group_by: str = ""
    connect: str = ""
    selection: Selection = field(default_factory=dict)


_SCALARS = {
    "step": "step_path",
    "target": "step_target",
    "measurement": "measurement_name",
    "characteristic": "characteristic",
    "pin": "uut_pin",
    "part": "part",
    "station": "station",
    "since": "since",
    "until": "until",
    "preset": "preset",
    "x": "x",
    "facet": "facet",
    "group": "group_by",
    "connect": "connect",
}


def state_to_params(state: ExploreState) -> dict[str, Any]:
    """The URL's query parameters for ``state``; empty values are left out (defaults stay
    out of the URL). A chosen input value is ``where=<input>=<value>``."""
    params: dict[str, Any] = {}
    for key, attr in _SCALARS.items():
        value = getattr(state, attr)
        if value:
            params[key] = value
    if state.phases:
        params["phase"] = list(state.phases)
    if state.outcomes:
        params["outcome"] = list(state.outcomes)
    if state.include_retried:
        params["retried"] = "1"
    where = [f"{n}={v}" for n, chosen in sorted(state.selection.items()) for v in chosen]
    if where:
        params["where"] = where
    return params


def state_from_query(query: dict[str, list[str]]) -> ExploreState:
    """The inverse of :func:`state_to_params` (``query`` maps each key to its values)."""
    state = ExploreState()
    for key, attr in _SCALARS.items():
        values = query.get(key) or []
        if values:
            setattr(state, attr, values[0])
    state.phases = list(query.get("phase") or [])
    state.outcomes = list(query.get("outcome") or [])
    state.include_retried = (query.get("retried") or [""])[0] in ("1", "true")
    for item in query.get("where") or []:
        name, sep, value = item.partition("=")
        if sep and name:
            state.selection.setdefault(name, []).append(value)
    return state
