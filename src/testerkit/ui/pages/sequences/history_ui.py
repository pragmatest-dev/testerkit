"""The past readings of the sequence editor as drawn: under each limit and on the History tab."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import background_tasks, run, ui
from pydantic import BaseModel, ConfigDict

from testerkit.models.test_config import Limit
from testerkit.ui.editor import readings as kit
from testerkit.ui.editor import session
from testerkit.ui.editor.controls import button
from testerkit.ui.editor.elements import el, hit, why
from testerkit.ui.editor.keeping import redrawn
from testerkit.ui.editor.marks import limit_strip
from testerkit.ui.editor.values import count_text, plain, unit_text
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import readings
from testerkit.ui.pages.sequences.limits_ui import limit_words, number_of
from testerkit.ui.pages.sequences.sweeps_ui import SweepPage

_LOADING = "reading past results…"
_FAILED = "Past results cannot be read."
_FULL = "too many readings to show here"
_NONE = "No readings yet. They appear after the first run."
_LISTED = 5  # the units the History tab lists


class Past(BaseModel):
    """What was read for one step; ``failed`` when the store could not be read."""

    model_config = ConfigDict(frozen=True)

    histories: dict[str, readings.History] = {}
    failed: bool = False


class HistoryPage(SweepPage):
    """What the sequence editor's page does with past readings."""

    editable: bool = True
    """Whether what is shown can be changed."""

    def __init__(self, id: str, root: Any, tab: str, select: str) -> None:
        super().__init__(id, root, tab, select)
        self.past: dict[str, Past] = {}
        """By step, kept while the page is open."""
        self._read_for: dict[str, tuple[str, ...]] = {}
        self.saved: dict[tuple[str, str], Limit | None] = {}
        """The limit of each step and name as the files hold it."""

    def ready(self) -> None:
        kit.watch_runs(self._run_ended)

    def _keep_saved(self) -> None:
        """Note the limits as the files hold them, so call it after each read."""
        if not self.ws.changed():
            self.saved = {
                (step, m.name): m.bound
                for step, row in self.sequence.rows.items()
                for m in row.measures
            }

    def render(self) -> None:
        super().render()
        self._want_past()

    def render_panel(self) -> None:
        super().render_panel()
        self._want_past()

    def _run_ended(self) -> None:
        """Read again; what is shown stays until the answer is there."""
        if self.frame.element.is_deleted:
            return
        self._read_for.clear()
        with self.frame.element:
            self._want_past()

    def _want_past(self) -> None:
        """Read the past readings of the picked step, once for the names it measures."""
        step = self.selection().partition("|")[2]
        row = self.sequence.rows.get(step)
        if row is None or row.kind != "test" or not row.measures:
            return
        names = tuple(m.name for m in row.measures)
        if self._read_for.get(step) != names:
            self._read_for[step] = names
            background_tasks.create(self._load_past(step, names), name="step-readings")

    async def _load_past(self, step: str, names: tuple[str, ...]) -> None:
        try:
            found = await run.io_bound(readings.past_readings, step, self.id, names)
            past = Past(histories=found or {})
        except Exception:  # no history is a line in the panel, not a broken editor
            session.logger.exception("reading past measurements failed")
            past = Past(failed=True)
        if self._read_for.get(step) != names or self.frame.element.is_deleted:
            return
        if self.past.get(step) == past:
            return
        self.past[step] = past
        with self.frame.element:
            self.render_panel()  # fills the places that show them, and nothing else

    def _history(self, step: str, m: data.Measure) -> tuple[str, readings.History]:
        """The readings of a measurement, or the line that says why there are none."""
        past = self.past.get(step)
        if past is None or (m.name not in past.histories and self._read_for.get(step) is None):
            return _LOADING, readings.History()
        if past.failed:
            return _FAILED, readings.History()
        history = past.histories.get(m.name, readings.History())
        return (_FULL if history.full else ""), history

    def _judged(self, m: data.Measure, history: readings.History) -> readings.Judged:
        return readings.judge(history, m.bound, m.raw_unit)

    def _strip(self, m: data.Measure, marks: list[float], height: int) -> None:
        bound = m.bound
        if bound is not None:
            limit_strip(bound.low, bound.high, marks, height=height)
        elif marks:  # nothing judges them
            limit_strip(None, None, marks, height=height)
        elif m.low or m.high:
            limit_strip(number_of(m.low), number_of(m.high), height=height)

    # -- under a limit ------------------------------------------------------------

    def _in_place(self, step: str, classes: str, draw: Callable[[], None]) -> None:
        """Draw what depends on the past readings, and again when other ones arrive, so the
        rest of the panel, and what is being typed in it, stays as it is."""
        box = el("div", classes)
        drawn: list[Past | None] = []

        def fill() -> None:
            past = self.past.get(step)
            if drawn and drawn[0] is past:
                return
            drawn[:] = [past]
            with redrawn(box):
                draw()

        fill()
        self._panel_sync.append(fill)

    def _past_block(self, step: str, m: data.Measure) -> None:
        """The strip under a limit and one line on the past readings. Its height is the same
        before and after they arrive."""
        self._in_place(step, "tk-past", lambda: self._under_limit(step, m))

    def _under_limit(self, step: str, m: data.Measure) -> None:
        line, history = self._history(step, m)
        found = self._judged(m, history)
        swept = self.sequence.rows[step].loops
        with el("div", "tk-pstrip"):
            self._strip(m, found.marks, 18)
        with el("div", "tk-pline"):
            if line:
                why(line)
            elif not found.marks and not found.unjudged:
                pass  # a step without history shows no number
            elif m.bound is None:
                why(_range_line(found))
            elif not found.units:
                why(_unjudged_line(found))
            else:
                under = self._by_sequence(step, m, history)
                with hit("tk-lk tk-would", lambda: self.frame.panel.select("hist")) as link:
                    _would(found)
                    if under is not None:
                        el("span", "tk-mute tk-byseq", _against_sequence(found, under))
                link.mark(f"{m.name} past")
                link.props["aria-label"] = f"{m.name}: history"
        if found.units and found.unjudged and not line:
            why(_unjudged_line(found))
        if swept and m.bound is not None and (found.marks or step not in self.past):
            why("worst vector of each run")

    def _by_sequence(self, step: str, m: data.Measure, history: readings.History) -> int | None:
        """How many units would fail the sequence's limit, where the profile of the tab has
        another one."""
        was = self._sequence_measure(step, m.name) if self.layer else None
        if was is None or was.bound is None or was.bound == m.bound:
            return None
        found = readings.judge(history, was.bound, was.bound.unit or "")
        return sum(not u.passes for u in found.units)

    # -- the History tab ------------------------------------------------------------

    def _history_panel(self, row: data.Row) -> None:
        if not row.measures:
            why("The test names no measurement.")
        for m in row.measures:
            with el("div", "tk-limit"):
                with el("div", "tk-ln1"):
                    el("b", "", m.name)
                    with el("span", "tk-hsaid"):
                        el("span", "tk-mute", limit_words(m))
                        show_limits = lambda: self.frame.panel.select("lim")  # noqa: E731
                        button("Change", show_limits, ghost=True, small=True)
                self._in_place(row.name, "tk-past", lambda m=m: self._history_block(row, m))

    def _history_block(self, row: data.Row, m: data.Measure) -> None:
        line, history = self._history(row.name, m)
        found = self._judged(m, history)
        if not line and not found.marks and not found.unjudged:
            why(_NONE)
            return
        with el("div", "tk-pstrip tk-tall"):
            self._strip(m, found.marks, 24)
        if line:
            why(line)
            return
        if m.bound is None:
            why(_range_line(found))
            return
        if not found.units:
            why(_unjudged_line(found))
            return
        # what the limit being typed is set against
        if self.layer:
            was = self._sequence_measure(row.name, m.name)
            saved = was.bound if was else None
            named, passed_said = "the sequence's limit", "passes the sequence"
        else:
            saved = self.saved.get((row.name, m.name))
            named, passed_said = "saved limit", "passed before"
        before = None
        if saved is not None and saved != m.bound:
            before = readings.judge(history, saved, saved.unit or "")
        failing = [u for u in found.units if not u.passes]
        with el("div", "tk-verdict"):
            _would(found)
            if before is not None:
                failed = sum(not u.passes for u in before.units)
                el("span", "tk-mute", f"{named}: {failed}")
        order = "Newest first" if failing else "Closest to the limit"
        why(order + (", worst vector of each run" if row.loops else ""))
        closest = sorted(found.units, key=lambda u: u.room if u.room is not None else 0.0)
        passed = {u.run for u in before.units if u.passes} if before else set()
        with el("div", "tk-ut"):
            for unit in (failing or closest)[:_LISTED]:
                self._unit_line(unit, found.unit, passed, passed_said)
        if len(failing) > _LISTED:
            why(f"and {len(failing) - _LISTED} more")
        if found.unjudged:
            why(_unjudged_line(found))

    def _unit_line(
        self, unit: readings.Unit, shown: str, passed: set[str], passed_said: str
    ) -> None:
        said = unit_text(shown)
        ui.link(unit.serial or "no serial", f"/results/{unit.run}").classes("tk-mono tk-one")
        el("b", "", f"{_number_text(unit.value)} {said}".strip())
        if not unit.passes:
            verdict = passed_said if unit.run in passed else "fails"
        elif unit.room is None:
            verdict = "passes"
        else:
            verdict = f"{_number_text(unit.room)} {said}".strip() + " to spare"
        el("span", "tk-mute", verdict)


def _number_text(value: float) -> str:
    return str(plain(float(f"{value:.6g}")))


def _last(found: readings.Judged) -> str:
    """``the last unit``, ``the last 5 units``."""
    n = len(found.units)
    return "the last unit" if n == 1 else f"the last {count_text(n, 'unit')}"


def _range_line(found: readings.Judged) -> str:
    low, high = _number_text(min(found.marks)), _number_text(max(found.marks))
    return f"{low} to {high} {unit_text(found.unit)}".strip() + f" in {_last(found)}."


def _unjudged_line(found: readings.Judged) -> str:
    said = " or ".join(unit_text(u) for u in found.other_units)
    units = count_text(found.unjudged, "unit")
    verb = "is" if found.unjudged == 1 else "are"
    return f"{units} recorded in {said} {verb} not judged"


def _against_sequence(found: readings.Judged, failing: int) -> str:
    """What follows ``_would`` where the sequence has another limit, of which ``failing`` units
    would fail."""
    if not all(u.passes for u in found.units):
        return f", {failing or 'none'} with the sequence's limit"
    if failing:
        return f"; {failing} would fail the sequence's limit"
    return ", also with the sequence's limit"


def _would(found: readings.Judged) -> None:
    failing = sum(not u.passes for u in found.units)
    one = len(found.units) == 1
    if failing:
        el(
            "b",
            "tk-failing",
            f"Would fail {_last(found) if one else f'{failing} of {_last(found)}'}",
        )
    else:
        el("b", "", f"Would pass {'' if one else 'all of '}{_last(found)}")
