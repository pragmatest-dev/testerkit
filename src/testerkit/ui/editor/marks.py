"""The editors' pictures: limits with past readings, a range, a calibration period."""

from __future__ import annotations

import html
from collections.abc import Sequence
from datetime import date
from math import ceil, floor, isfinite, isnan, log10

from nicegui import ui
from pydantic import BaseModel, ConfigDict

_WIDTH = 100  # the strip's own horizontal units; the drawing stretches to its box


class Mark(BaseModel):
    """A value marked on a range ruler."""

    model_config = ConfigDict(frozen=True)

    value: float
    label: str


def _outside(value: float, low: float | None, high: float | None) -> bool:
    return (low is not None and value < low) or (high is not None and value > high)


def _strip_scale(
    low: float | None, high: float | None, readings: Sequence[float]
) -> tuple[float, float]:
    """The values at the strip's two ends. Limits land at fixed places, so rows line up."""
    values = sorted(readings) or [low if low is not None else high or 0.0]
    smallest, largest = values[0], values[-1]
    if low is not None and high is not None:
        room = (high - low) or 1.0
        return low - room / 4, high + room / 4
    middle = values[len(values) // 2]
    if high is not None:
        room = max(high - middle, abs(high) * 0.02, (largest - smallest) * 0.6) or 1.0
        return high - room * 1.7, high + room * 0.45
    if low is not None:
        room = max(middle - low, abs(low) * 0.02, (largest - smallest) * 0.6) or 1.0
        return low - room * 0.45, low + room * 1.7
    pad = (largest - smallest) * 0.5 or 1.0
    return smallest - pad, largest + pad


def reading_places(
    low: float | None, high: float | None, reading: float
) -> tuple[float, float, float] | None:
    """Where a limit strip has its low limit, its high limit and one reading, in percent.
    A side without a limit, or with an infinite one, reaches to the strip's end. None without
    limits, and for a reading that is not a number."""
    low = low if low is not None and isfinite(low) else None
    high = high if high is not None and isfinite(high) else None
    if (low is None and high is None) or isnan(reading):
        return None
    left, right = _strip_scale(low, high, [reading] if isfinite(reading) else [])

    def place(value: float | None, end: float) -> float:
        if value is None:
            return end
        return round(min(max((value - left) / ((right - left) or 1.0) * 100, 0.0), 100.0), 1)

    return place(low, 0.0), place(high, 100.0), place(reading, 0.0)


def limit_strip_svg(
    low: float | None,
    high: float | None,
    readings: Sequence[float] = (),
    *,
    base: tuple[float | None, float | None] | None = None,
    middle: float | None = None,
    height: int = 18,
) -> str:
    """The strip's drawing: a tick for each reading, red outside the limits, between two rails.

    ``base`` is another pair of limits to take the scale from, so rows of one spec share it; a
    row whose limits do not fit on that scale has its own.
    Without limits nothing is judged: ``middle`` is a thin mark and every reading is grey.
    """
    unjudged = low is None and high is None
    if unjudged and middle is not None:
        reach = max([abs(v - middle) * 1.25 for v in readings] + [abs(middle) * 0.02]) or 1.0
        left, right = middle - reach, middle + reach
    else:
        left, right = _strip_scale(*(base or (low, high)), readings)
        off = (low is not None and low < left) or (high is not None and high > right)
        if base and off:  # a rail, and the readings by it, would be drawn over at the edge
            left, right = _strip_scale(low, high, readings)

    def x(value: float) -> float:
        return min(max((value - left) / ((right - left) or 1.0) * _WIDTH, 0), _WIDTH)

    ticks: dict[str, bool] = {}  # one for each place, however many readings stand there
    for value in readings:
        at = f"{x(value):.2f}"
        ticks[at] = ticks.get(at, False) or _outside(value, low, high)
    inside = "".join(f"M{at} 4V{height - 4}" for at, out in ticks.items() if not out)
    outside = "".join(f"M{at} 1V{height - 1}" for at, out in ticks.items() if out)
    start = x(low) if low is not None else 0.0
    end = x(high) if high is not None else float(_WIDTH)
    fixed = 'vector-effect="non-scaling-stroke"'
    if unjudged:
        ground = (
            f'<path d="M0 {height / 2:g}H{_WIDTH}" stroke="var(--tk-line-strong)" '
            f'stroke-dasharray="2 3" {fixed}/>'
        )
        if middle is not None:
            ground += (
                f'<path d="M{x(middle):.2f} 2V{height - 2}" stroke="var(--tk-text-muted)" '
                f'stroke-width="1" {fixed}/>'
            )
    else:
        ground = (
            f'<rect x="{start:.2f}" y="2" width="{max(0, end - start):.2f}" '
            f'height="{height - 4}" fill="var(--tk-band)"/>'
        )
    rails = "".join(
        f'<path d="M{at:.2f} 0V{height}" stroke="var(--tk-band-edge)" stroke-width="2" {fixed}/>'
        for at, limit in ((start, low), (end, high))
        if limit is not None
    )
    missed = sum(_outside(v, low, high) for v in readings)
    name = f"Limits and past readings: {len(readings)} readings, {missed} outside"
    if not readings and not unjudged:
        sides = (("low", low), ("high", high))
        said = ", ".join(f"{side} {value:g}" for side, value in sides if value is not None)
        name = f"Limits: {said}"
    if unjudged and (readings or middle is not None):
        name = f"Past readings: {len(readings)} readings, no limits"
    return (
        f'<svg width="100%" height="{height}" viewBox="0 0 {_WIDTH} {height}" '
        f'preserveAspectRatio="none" role="img" aria-label="{name}">{ground}'
        f'<path d="{inside}" stroke="var(--tk-dot)" stroke-opacity=".34" '
        f'stroke-width="1.2" {fixed}/>'
        f'<path d="{outside}" stroke="var(--tk-fail)" stroke-width="1.8" {fixed}/>{rails}</svg>'
    )


def limit_strip(
    low: float | None,
    high: float | None,
    readings: Sequence[float] = (),
    *,
    base: tuple[float | None, float | None] | None = None,
    height: int = 18,
) -> ui.html:
    """A limit strip. To redraw it, set its ``content`` to ``limit_strip_svg(...)``."""
    drawing = limit_strip_svg(low, high, readings, base=base, height=height)
    return ui.html(drawing, sanitize=False).classes("tk-strip")


def range_ruler_html(
    low: float | None,
    high: float | None,
    *,
    scale: tuple[float, float],
    marks: Sequence[Mark] = (),
) -> str:
    """A range on a logarithmic ruler from ``scale[0]`` to ``scale[1]`` (both above zero).

    A mark outside the range is red. A range with no ``high`` draws no band.
    """
    first, last = log10(scale[0]), log10(scale[1])

    def x(value: float) -> float:
        if value <= 0:
            return 0.0
        return min(max((log10(value) - first) / (last - first) * 100, 0), 100)

    drawing, said = "", []
    if high is not None:
        start = x(low) if low is not None else 0.0
        width = max(1.0, x(high) - start)
        drawing += f'<i style="left:{start:.3f}%;width:{width:.3f}%"></i>'
        said.append(f"up to {high:g}" if low is None else f"{low:g} to {high:g}")
    for mark in marks:
        bad = _outside(mark.value, low, high)
        title = html.escape(mark.label)
        drawing += (
            f'<u class="{"tk-bad" if bad else ""}" style="left:{x(mark.value):.3f}%" '
            f'title="{title}"></u>'
        )
        said.append(f"{mark.label}{', outside the range' if bad else ''}")
    name = html.escape("Range: " + "; ".join(said) if said else "No range")
    return f'<span class="tk-ruler" role="img" aria-label="{name}">{drawing}</span>'


def range_ruler(
    low: float | None,
    high: float | None,
    *,
    scale: tuple[float, float],
    marks: Sequence[Mark] = (),
) -> ui.html:
    """:func:`range_ruler_html` as an element."""
    drawing = range_ruler_html(low, high, scale=scale, marks=marks)
    return ui.html(drawing, sanitize=False).classes("w-full")


def _place(day: date, today: date, span_days: int) -> float:
    """Where ``day`` falls, in percent, on a line that has today in its middle."""
    return min(max(((day - today).days + span_days) / (2 * span_days) * 100, 0), 100)


def timeline_axis(today: date, *, span_days: int = 400) -> ui.html:
    """The month names over calibration timeline rows, every third month."""
    drawing = ""
    for offset in range(-12, 13, 3):
        year, month = divmod(today.year * 12 + today.month - 1 + offset, 12)
        day = date(year, month + 1, min(today.day, 28))
        if abs((day - today).days) > span_days:
            continue
        text = f"{day:%b %y}" if day.month <= 3 else f"{day:%b}"
        drawing += f'<i style="left:{_place(day, today, span_days):.3f}%">{text}</i>'
    return ui.html(
        f'<span class="tk-axis" aria-hidden="true">{drawing}</span>', sanitize=False
    ).classes("w-full")


def calibration_timeline(
    last: date | None,
    due: date | None,
    *,
    today: date,
    tone: str = "",
    span_days: int = 400,
) -> ui.html:
    """One calibration period against today. ``tone`` is "", "warn" or "fail".

    With no ``last`` date only the due date is marked; with no ``due`` date, only today.
    """
    tone_class = f"tk-{tone}" if tone else ""
    drawing = f'<u style="left:{_place(today, today, span_days):.3f}%"></u>'
    said = "No calibration date"
    if due is not None:
        end = _place(due, today, span_days)
        if last is None:
            drawing += f'<i class="{tone_class}" style="left:calc({end:.3f}% - 3px);width:3px"></i>'
            said = f"Calibration due {due.isoformat()}"
        else:
            start = _place(last, today, span_days)
            drawing += (
                f'<i class="{tone_class}" style="left:{start:.3f}%;'
                f'width:{max(0, end - start):.3f}%"></i>'
            )
            said = f"Calibrated {last.isoformat()}, due {due.isoformat()}"
    return ui.html(
        f'<span class="tk-line" role="img" aria-label="{said}">{drawing}</span>', sanitize=False
    ).classes("w-full")


class Window(BaseModel):
    """What one condition row allows between ``start`` and ``end`` along an axis; an open
    end spans the chart."""

    model_config = ConfigDict(frozen=True)

    start: float | None = None
    end: float | None = None
    low: float
    high: float


def condition_chart_svg(windows: Sequence[Window], *, unit: str, axis_unit: str, label: str) -> str:
    edges = sorted({v for w in windows for v in (w.start, w.end) if v is not None})
    if len(edges) < 2 or edges[-1] <= edges[0]:
        return ""
    pad = (edges[-1] - edges[0]) * 0.04
    first, last = edges[0] - pad, edges[-1] + pad
    bottom = min(w.low for w in windows)
    top = max(w.high for w in windows)
    room = (top - bottom) * 0.25 or 1.0
    bottom, top = bottom - room, top + room

    def x(value: float) -> float:
        return 46 + (value - first) / (last - first) * 292

    def y(value: float) -> float:
        return 10 + (top - value) / (top - bottom) * 96

    def width(window: Window) -> float:
        low = first if window.start is None else window.start
        high = last if window.end is None else window.end
        return high - low

    drawing = '<rect x="46" y="10" width="292" height="96" fill="var(--tk-surface-sunken)"/>'
    for w in sorted(windows, key=width, reverse=True):
        start = x(first if w.start is None else w.start)
        end = x(last if w.end is None else w.end)
        drawing += (
            f'<rect x="{start:.1f}" y="{y(w.high):.1f}" width="{end - start:.1f}" '
            f'height="{y(w.low) - y(w.high):.1f}" fill="var(--tk-band)"/>'
            f'<path d="M{start:.1f} {y(w.high):.1f}H{end:.1f}M{start:.1f} {y(w.low):.1f}'
            f'H{end:.1f}" stroke="var(--tk-band-edge)" stroke-width="2.2"/>'
        )
    text = 'font-size="11" fill="var(--tk-text-muted)"'
    for value in (bottom + room, top - room):
        drawing += f'<text x="39" y="{y(value) + 4:.1f}" text-anchor="end" {text}>{value:g}</text>'
    for value, anchor in ((edges[0], "start"), (edges[-1], "end")):
        said = f"{value:g}" + (f" {axis_unit}" if anchor == "end" else "")
        drawing += (
            f'<text x="{x(value):.1f}" y="124" text-anchor="{anchor}" {text}>'
            f"{html.escape(said)}</text>"
        )
    drawing += f'<text x="0" y="124" {text}>{html.escape(unit)}</text>'
    return (
        f'<svg width="100%" viewBox="0 0 352 132" role="img" '
        f'aria-label="{html.escape(label)}">{drawing}</svg>'
    )


_WAVE = 200  # the wave's own horizontal units
_WAVE_STEPS = 600


def run_wave_svg(values: Sequence[float], *, hold: int, total: int, log: bool = False) -> str:
    """A name's values over a run of ``total`` vectors, each held for ``hold`` of them, like a
    timing diagram: an outer loop is a slow stair, an inner one repeats."""
    low, high = min(values), max(values)

    def y(value: float) -> float:
        if high == low:
            return 10
        part = log10(value / low) / log10(high / low) if log else (value - low) / (high - low)
        return 17 - 14 * part

    drawn = min(total, _WAVE_STEPS)
    path = "".join(
        f"{'V' if at else 'M0 '}{y(values[at // hold % len(values)]):.1f}"
        f"H{(at + 1) / drawn * _WAVE:.2f}"
        for at in range(drawn)
    )
    return (
        f'<svg class="tk-wave" viewBox="0 0 {_WAVE} 20" preserveAspectRatio="none" '
        f'aria-hidden="true"><path d="{path}" fill="none" stroke="currentColor" '
        f'stroke-width="1.4" vector-effect="non-scaling-stroke"/></svg>'
    )


_AXIS_DOTS = 300


def value_axis_svg(
    values: Sequence[float], *, log: bool = False, scale: Sequence[float] = ()
) -> str:
    """The values on a line from the smallest to the largest, with a tick at each decade of a
    log scale. ``scale`` is other values that the line spans too, so several lines share it."""
    low, high = min(scale or values), max(scale or values)
    log = log and low > 0 and high > low

    def x(value: float) -> float:
        if high == low:
            return 160
        part = log10(value / low) / log10(high / low) if log else (value - low) / (high - low)
        return 8 + 304 * part

    ticks = ""
    if log:
        for power in range(floor(log10(low)), ceil(log10(high)) + 1):
            if low * 0.999 <= 10**power <= high * 1.001:
                at = f"{x(10**power):.1f}"
                ticks += f'<line x1="{at}" x2="{at}" y1="1" y2="17" stroke="var(--tk-text-muted)"/>'
    dots = "".join(
        f'<circle cx="{x(value):.1f}" cy="9" r="3" fill="var(--tk-accent)" fill-opacity=".75"/>'
        for value in values[:_AXIS_DOTS]
    )
    return (
        '<svg class="tk-axis" width="100%" height="18" viewBox="0 0 320 18" aria-hidden="true">'
        f'<line x1="4" x2="316" y1="9" y2="9" stroke="var(--tk-line-strong)"/>{ticks}{dots}</svg>'
    )
