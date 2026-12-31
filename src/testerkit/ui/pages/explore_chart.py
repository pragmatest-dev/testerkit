"""ECharts options for the Measurements page: summary cells, drawn one by one.

A cell is drawn from its stored summary only: a min-max bar, a box of the mean ± one standard
deviation, a tick at the mean, a dot when it holds one value, its failure count above it and
its limits as dashes beside it. Cells are never joined by lines; the one exception is the
Connect option, offered for a numeric X. Exact quartiles (a box plot) exist only in the raw
values panel, from :func:`raw_box_option`.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from testerkit.data.read_models import StatsPart, merge_stats
from testerkit.ui.pages.explore_model import (
    NO_VALUE,
    Cell,
    InputSetInfo,
    format_value,
    is_numeric,
    margin,
    set_label,
    value_key,
    value_options,
)
from testerkit.ui.shared.theme import CHART_COLOURS, colour, data_range, line_type, series_dash

_PALETTE = [colour(f"chart-{n}") for n in range(1, CHART_COLOURS + 1)]
_BOX_HALF_WIDTH = 6
# Cells sharing an X in a panel are spread by this many pixels each, within this limit either
# side of the X. The renderer shrinks the spread so it stays within 40% of the pixel distance
# to the neighbouring X on that axis, so a cell is never drawn across to another X's value.
_JITTER_STEP_PX = 10
_JITTER_MAX_PX = 24
_JITTER_REACH = 0.4

# The one cell renderer. Data: [x, mean, vmin, vmax, mean-std, mean+std, low, high, failures,
# dx, gap, dash]; ``dx`` is the jitter in pixels for cells that share an X, ``gap`` the smallest
# distance between two X values of the panel in axis units (0 when there is no neighbour).
# ``dash`` is above 0 when the colour repeats an earlier series': an outline, dashed or dotted.
_RENDER_ITEM = (
    """(params, api) => {
  const v = (i) => api.value(i);
  const x = v(0), mean = v(1), vmin = v(2), vmax = v(3), lo = v(4), hi = v(5);
  const low = v(6), high = v(7), fails = v(8), dx = v(9), gap = v(10);
  const reach = gap > 0 ? __REACH__ * api.size([gap, 0])[0] : Infinity;
  const px = api.coord([x, mean])[0] + dx * Math.min(1, reach / __MAX__);
  const yAt = (value) => api.coord([x, value])[1];
  const color = api.visual('color');
  const dash = [null, [4, 3], [1.5, 2.5]][v(11)];
  const kids = [];
  const w = __W__;
  if (vmin === vmax) {
    kids.push({type: 'circle', shape: {cx: px, cy: yAt(mean), r: 3.5}, style: dash
      ? {fill: window.tkColor('surface-raised'), stroke: color, lineWidth: 1.5}
      : {fill: color}});
  } else {
    kids.push({type: 'line', shape: {x1: px, y1: yAt(vmin), x2: px, y2: yAt(vmax)},
               style: {stroke: color, lineWidth: 1.5, lineDash: dash}});
    kids.push({type: 'rect', shape: {x: px - w, y: yAt(hi), width: 2 * w,
               height: Math.max(yAt(lo) - yAt(hi), 1)},
               style: dash ? {fill: 'none', stroke: color, lineWidth: 1.5, lineDash: dash}
                           : {fill: color, opacity: 0.25, stroke: color}});
    kids.push({type: 'line', shape: {x1: px - w, y1: yAt(mean), x2: px + w, y2: yAt(mean)},
               style: {stroke: color, lineWidth: 2.5}});
  }
  for (const limit of [low, high]) {
    if (Number.isFinite(limit)) {
      kids.push({type: 'line', shape: {x1: px - w - 4, y1: yAt(limit), x2: px + w + 4,
                 y2: yAt(limit)}, style: {stroke: window.tkColor('band-edge'),
                 lineWidth: 1.2, lineDash: [3, 2]}});
    }
  }
  if (fails > 0) {
    kids.push({type: 'text', style: {text: '\\u2715' + fails, x: px, y: yAt(vmax) - 12,
               fill: window.tkColor('fail'), fontSize: 11, textAlign: 'center'}});
  }
  return {type: 'group', children: kids};
}""".replace("__W__", str(_BOX_HALF_WIDTH))
    .replace("__REACH__", str(_JITTER_REACH))
    .replace("__MAX__", str(_JITTER_MAX_PX))
)


@dataclass
class DrawCell:
    """One cell with where it sits: panel, series and X."""

    cell: Cell
    panel: str
    series: str
    color_key: str
    x: float | str
    tip: str


@dataclass
class ChartPlan:
    """What the chart draws: cells in panels, an X axis, one shared Y range."""

    x_kind: str  # "value" | "category" | "time"
    x_name: str
    y_name: str
    panels: list[str]
    cells: list[DrawCell]
    categories: list[str] = field(default_factory=list)
    connect: str = ""
    facet_name: str = ""
    # panel key (the facet value's exact key) -> its title text
    panel_labels: dict[str, str] = field(default_factory=dict)

    @property
    def x_range(self) -> tuple[float, float] | None:
        """A numeric or time X axis, padded so edge cells are not cut off."""
        if self.x_kind == "category":
            return None
        xs = [float(d.x) for d in self.cells]
        if not xs:
            return None
        lo, hi = min(xs), max(xs)
        day_ms = 86_400_000.0
        pad = (hi - lo) * 0.06 or (day_ms if self.x_kind == "time" else abs(hi) * 0.1 or 1.0)
        if self.x_kind == "time":
            pad = max(pad, day_ms * 0.7)
        return lo - pad, hi + pad

    @property
    def y_range(self) -> tuple[float, float] | None:
        """One Y range for every panel: all cells' values and limits, padded."""
        values: list[float] = []
        for d in self.cells:
            s = d.cell.stats
            if s.vmin is None or s.vmax is None:
                continue
            values += [s.vmin, s.vmax]
            values += [v for v in (d.cell.limit_low, d.cell.limit_high) if v is not None]
        if not values:
            return None
        lo, hi = min(values), max(values)
        pad = (hi - lo) * 0.08 or abs(hi) * 0.05 or 1.0
        return lo - pad, hi + pad


def _cell_tip(cell: Cell, label: str) -> str:
    s = cell.stats
    unit = f" {cell.unit}" if cell.unit else ""
    std = cell.std
    lines = [
        f"<b>{label}</b>" + (f" · {cell.group}" if cell.group else ""),
        f"n = {s.n:,} of {s.row_count:,} rows",
        f"mean {s.mean:.6g}{unit}" + (f" ± {std:.3g}" if std is not None else ""),
        f"min {s.vmin:.6g} · max {s.vmax:.6g}{unit}",
    ]
    low, high = cell.limit_low, cell.limit_high
    if low is not None or high is not None:
        lines.append(
            "limits "
            + (f"{low:.6g}" if low is not None else "–")
            + " … "
            + (f"{high:.6g}" if high is not None else "–")
        )
        m = margin(cell)
        if m is not None:
            lines.append(f"margin {m:.4g}{unit}")
    if cell.failures:
        lines.append(f"<span style='color:var(--tk-fail)'>{cell.failures:,} failed</span>")
    return "<br/>".join(lines)


def _condition_value(value: Any) -> tuple:
    """Order numbers by value, then other inputs by text, with missing values last."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        if not (isinstance(value, float) and math.isnan(value)):
            return (0, value)
    return (1, value is None, value_key(value))


def build_parametric_plan(
    cells: Sequence[Cell],
    sets: dict[str, InputSetInfo],
    *,
    x_input: str,
    facet_by: str | None,
    group_by: str | None,
    y_name: str,
    connect: str = "",
) -> ChartPlan:
    """Cells against one input's value: other inputs become series, a facet input becomes
    panels, a group colours (and splits) the series. A non-numeric X draws its categories."""
    all_sets = list(sets.values())
    numeric = is_numeric(all_sets, x_input)
    x_labels = {} if numeric else value_options(all_sets, x_input)
    drawn: list[DrawCell] = []
    panel_labels: dict[str, str] = {}
    for c in cells:
        info = sets.get(c.code)
        if (
            info is None
            or c.stats.mean is None
            or x_input not in info.values
            or info.values[x_input] is None  # a set with no value for X has no place on it
        ):
            continue
        others = [n for n in info.values if n not in (x_input, facet_by)]
        other_label = set_label(info, others) if others else ""
        series = " · ".join(p for p in (other_label, c.group) if p) or y_name
        color_key = (c.group or NO_VALUE) if group_by else (other_label or y_name)
        panel = ""
        if facet_by:
            panel = value_key(info.values.get(facet_by))
            panel_labels[panel] = format_value(info.values.get(facet_by), info.units.get(facet_by))
        raw_x = info.values[x_input]
        x: float | str = float(raw_x) if numeric else x_labels[value_key(raw_x)]
        drawn.append(DrawCell(c, panel, series, color_key, x, _cell_tip(c, set_label(info))))

    def series_order(d: DrawCell) -> tuple:
        # Colours and the legend follow the first appearance of each series. Order by
        # the inputs that define it, independent of the X value, panel and query order.
        conditions = tuple(
            (name, _condition_value(value))
            for name, value in sorted(sets[d.cell.code].values.items())
            if name not in (x_input, facet_by)
        )
        return (d.color_key if group_by else "", conditions, d.series)

    drawn.sort(key=series_order)
    panels = sorted({d.panel for d in drawn})
    if facet_by:
        order = list(value_options(all_sets, facet_by))
        panels = sorted(panels, key=lambda p: order.index(p) if p in order else len(order))
    return ChartPlan(
        x_kind="value" if numeric else "category",
        x_name=x_input,
        y_name=y_name,
        panels=panels or [""],
        cells=drawn,
        categories=list(x_labels.values()),
        connect=connect if numeric else "",
        facet_name=facet_by or "",
        panel_labels=panel_labels,
    )


def build_trend_plan(
    cells: Sequence[Cell],
    sets: dict[str, InputSetInfo],
    *,
    group_by: str | None,
    y_name: str,
    color_by_series: bool = False,
    day_label: str = "UTC day",
) -> ChartPlan:
    """Day cells against calendar days: one series per input set (and group). Colours follow
    the group, else the input set; ``color_by_series`` gives every series its own colour (the
    overlay of several selected cells). ``day_label`` names the X axis: how the stations in
    view cut their days (see ``MeasurementsQuery.station_day_label``)."""
    drawn: list[DrawCell] = []
    for c in cells:
        info = sets.get(c.code)
        if info is None or c.day is None or c.stats.mean is None:
            continue
        label = set_label(info)
        series = " · ".join(p for p in (label, c.group) if p)
        x = datetime(c.day.year, c.day.month, c.day.day, tzinfo=UTC).timestamp() * 1000
        drawn.append(
            DrawCell(
                c,
                "",
                series,
                series if color_by_series else (c.group or NO_VALUE) if group_by else label,
                x,
                _cell_tip(c, f"{c.day}"),
            )
        )
    return ChartPlan(
        x_kind="time", x_name=day_label, y_name=y_name, panels=[""], cells=drawn, connect=""
    )


def _x_gap(plan: ChartPlan, panel: str) -> float:
    """The smallest distance between two X values drawn in ``panel``, in axis units: one slot
    on a category axis, 0 when the panel has no second X."""
    if plan.x_kind == "category":
        return 1.0
    xs = sorted({float(d.x) for d in plan.cells if d.panel == panel})
    return min((b - a for a, b in zip(xs, xs[1:], strict=False)), default=0.0)


def _item(d: DrawCell, dx: float, gap: float, index: int, dash: int) -> dict[str, Any]:
    s, std = d.cell.stats, d.cell.std or 0.0
    assert s.mean is not None
    return {
        "value": [
            d.x,
            s.mean,
            s.vmin,
            s.vmax,
            s.mean - std,
            s.mean + std,
            d.cell.limit_low,
            d.cell.limit_high,
            d.cell.failures,
            dx,
            gap,
            dash,
        ],
        "tip": d.tip,
        "cell": index,
    }


def _connect_series(
    plan: ChartPlan, panel_index: int, series: str, items: list[DrawCell], color: str, line: str
) -> list[dict[str, Any]]:
    """The Connect option for one series: points merged per X value, sorted by X."""
    by_x: dict[float, list[StatsPart]] = {}
    for d in items:
        by_x.setdefault(float(d.x), []).append(d.cell.stats)
    merged = {x: merge_stats(parts) for x, parts in sorted(by_x.items())}
    base = {"xAxisIndex": panel_index, "yAxisIndex": panel_index, "silent": True, "z": 1}
    mean_line = {
        **base,
        "type": "line",
        "name": f"{series} (means)",
        "data": [[x, s.mean] for x, s in merged.items()],
        "symbol": "none",
        "lineStyle": {"color": color, "width": 1.2, "type": line},
        "itemStyle": {"color": color},
    }
    if plan.connect != "envelope":
        return [mean_line]
    out = [mean_line]

    def band(name: str, lows: list[list[Any]], widths: list[list[Any]], opacity: float) -> None:
        stack = f"{series}-{name}-{panel_index}"
        out.append(
            {
                **base,
                "type": "line",
                "name": f"{series} ({name} base)",
                "data": lows,
                "stack": stack,
                "symbol": "none",
                "lineStyle": {"opacity": 0},
                "itemStyle": {"opacity": 0},
            }
        )
        out.append(
            {
                **base,
                "type": "line",
                "name": f"{series} ({name})",
                "data": widths,
                "stack": stack,
                "symbol": "none",
                "lineStyle": {"opacity": 0},
                "areaStyle": {"color": color, "opacity": opacity},
                "itemStyle": {"opacity": 0},
            }
        )

    xs = list(merged)
    stds = {x: (statistics_std(s) if s.n > 1 else 0.0) for x, s in merged.items()}
    band(
        "range",
        [[x, merged[x].vmin] for x in xs],
        [[x, merged[x].vmax - merged[x].vmin] for x in xs],  # type: ignore[operator]
        0.10,
    )
    band(
        "std",
        [[x, merged[x].mean - stds[x]] for x in xs],  # type: ignore[operator]
        [[x, 2 * stds[x]] for x in xs],
        0.22,
    )
    return out


def statistics_std(s: StatsPart) -> float:
    """Sample standard deviation of a summary."""
    if s.n < 2 or s.m2 is None:
        return 0.0
    return (max(s.m2, 0.0) / (s.n - 1)) ** 0.5


def _jitter(plan: ChartPlan) -> dict[int, float]:
    """A small sideways offset, in pixels, for cells that would sit on top of each other:
    those in one panel at the same X. Every cell is otherwise drawn at its true X, and the
    spread depends only on how many cells share that X in that panel, never on how many
    series the whole chart has. With Connect on there is no offset, so the line passes
    through the drawn points."""
    if plan.connect:
        return {}
    shared: dict[tuple[str, float | str], list[int]] = {}
    for i, d in enumerate(plan.cells):
        shared.setdefault((d.panel, d.x), []).append(i)
    offsets: dict[int, float] = {}
    for members in shared.values():
        count = len(members)
        if count < 2:
            continue
        step = min(_JITTER_STEP_PX, 2 * _JITTER_MAX_PX / (count - 1))
        for slot, i in enumerate(sorted(members, key=lambda i: plan.cells[i].series)):
            offsets[i] = (slot - (count - 1) / 2) * step
    return offsets


def _legend_entry(key: str, index: int, color: str) -> str | dict[str, Any]:
    """A series in the legend; one whose colour repeats is an outline, as in the chart."""
    if not series_dash(index):
        return key
    outline = {"color": "transparent", "borderColor": color, "borderWidth": 1.5}
    return {"name": key, "itemStyle": {**outline, "borderType": line_type(index)}}


def build_option(plan: ChartPlan) -> dict[str, Any]:
    """The ECharts option for ``plan``: one grid per panel, one shared Y range."""
    n_panels = len(plan.panels)
    columns = min(n_panels, 3)
    rows = -(-n_panels // columns)
    y_range = plan.y_range
    order = {key: i for i, key in enumerate(dict.fromkeys(d.color_key for d in plan.cells))}
    colors = {key: _PALETTE[i % len(_PALETTE)] for key, i in order.items()}
    jitter = _jitter(plan)
    grids, x_axes, y_axes, titles, series = [], [], [], [], []
    for p, panel in enumerate(plan.panels):
        row, col = divmod(p, columns)
        width, height = 100 / columns, 100 / rows
        grids.append(
            {
                "left": f"{col * width + 6 / columns:.2f}%",
                "width": f"{width - 9 / columns:.2f}%",
                "top": f"{row * height + (12 if n_panels > 1 else 6) / rows:.2f}%",
                "height": f"{height - 22 / rows:.2f}%",
            }
        )
        x_axis: dict[str, Any] = {
            "gridIndex": p,
            "type": plan.x_kind,
            "name": plan.x_name if p >= n_panels - columns else "",
            "nameLocation": "middle",
            "nameGap": 28,
            "scale": True,
        }
        if plan.x_kind == "category":
            x_axis["data"] = plan.categories
        elif plan.x_range and plan.x_kind == "value":
            x_axis.update(data_range(*plan.x_range))
        elif plan.x_range:
            x_axis["min"], x_axis["max"] = plan.x_range
        if plan.x_kind == "time":
            x_axis["minInterval"] = 86_400_000
            x_axis["axisLabel"] = {"formatter": "{yyyy}-{MM}-{dd}"}
        x_axes.append(x_axis)
        y_axis: dict[str, Any] = {
            "gridIndex": p,
            "type": "value",
            "name": plan.y_name if col == 0 else "",
            "nameLocation": "middle",
            "nameGap": 46,
            "scale": True,
        }
        if y_range:
            y_axis.update(data_range(*y_range))
        y_axes.append(y_axis)
        if n_panels > 1:
            titles.append(
                {
                    "text": (
                        f"{plan.facet_name} = {plan.panel_labels.get(panel, panel)}"
                        if plan.facet_name
                        else panel
                    ),
                    "left": f"{col * width + width / 2:.2f}%",
                    "top": f"{row * height:.2f}%",
                    "textAlign": "center",
                    "textStyle": {"fontSize": 12},
                }
            )
        in_panel = [(i, d) for i, d in enumerate(plan.cells) if d.panel == panel]
        gap = _x_gap(plan, panel)
        for key in dict.fromkeys(d.color_key for _, d in in_panel):
            members = [(i, d) for i, d in in_panel if d.color_key == key]
            in_key = list(dict.fromkeys(d.series for _, d in members))
            data = []
            for i, d in members:
                value_item = _item(d, jitter.get(i, 0.0), gap, i, series_dash(order[key]))
                if plan.x_kind == "category":
                    value_item["value"][0] = plan.categories.index(str(d.x))
                data.append(value_item)
            series.append(
                {
                    "type": "custom",
                    "name": key,
                    "xAxisIndex": p,
                    "yAxisIndex": p,
                    "itemStyle": {"color": colors[key]},
                    ":renderItem": _RENDER_ITEM,
                    "encode": {"x": 0, "y": 1},
                    "data": data,
                    "z": 3,
                }
            )
            if plan.connect and plan.x_kind == "value":
                for s_name in in_key:
                    series += _connect_series(
                        plan,
                        p,
                        s_name,
                        [d for _, d in members if d.series == s_name],
                        colors[key],
                        line_type(order[key]),
                    )
    return {
        "animation": False,
        "useUTC": True,
        "tooltip": {":formatter": "(p) => (p.data && p.data.tip) ? p.data.tip : ''"},
        "legend": {
            "data": [_legend_entry(key, i, colors[key]) for key, i in order.items()],
            "top": 0,
            "type": "scroll",
            "show": len(colors) > 1,
        },
        "title": titles,
        "grid": grids,
        "xAxis": x_axes,
        "yAxis": y_axes,
        "series": series,
        "toolbox": {
            "right": 10,
            "feature": {"saveAsImage": {"title": "Save PNG", "name": "testerkit_measurements"}},
        },
    }


# ---------------------------------------------------------------------------
# Drill-down panel: exact box plot of loaded raw values
# ---------------------------------------------------------------------------


def quartiles(values: Sequence[float]) -> tuple[float, float, float, float, float]:
    """(min, Q1, median, Q3, max) of raw values, exact."""
    ordered = sorted(values)
    if len(ordered) == 1:
        v = ordered[0]
        return v, v, v, v, v
    q1, q2, q3 = statistics.quantiles(ordered, n=4, method="inclusive")
    return ordered[0], q1, q2, q3, ordered[-1]


def raw_box_option(
    values: Sequence[float],
    *,
    name: str,
    unit: str | None,
    limits: tuple[float | None, float | None],
) -> dict[str, Any]:
    """A box plot (median, quartiles, whiskers at min and max) of one cell's raw values, with
    the cell's limits as lines. Box plots are drawn only here, from loaded raw values."""
    lo, q1, med, q3, hi = quartiles(values)
    mark = [
        {"yAxis": v, "lineStyle": {"type": "dashed", "color": colour("band-edge")}}
        for v in limits
        if v is not None
    ]
    return {
        "animation": False,
        "tooltip": {"trigger": "item"},
        "grid": {"left": 70, "right": 20, "top": 20, "bottom": 30},
        "xAxis": {"type": "category", "data": [name]},
        "yAxis": {"type": "value", "scale": True, "name": unit or ""},
        "series": [
            {
                "type": "boxplot",
                "data": [[lo, q1, med, q3, hi]],
                "markLine": {
                    "silent": True,
                    "symbol": "none",
                    "data": mark,
                    "label": {"show": False},
                },
            }
        ],
    }
