"""The sweeps of the sequence editor as drawn: the Sweep tab of a step and of the sequence."""

from __future__ import annotations

from typing import Any

from nicegui import ui

from testerkit.ui.editor.controls import button
from testerkit.ui.editor.elements import el, hit, unmarked, why
from testerkit.ui.editor.keeping import redrawn
from testerkit.ui.editor.sweep_view import SweepShown, SweepTab
from testerkit.ui.editor.values import count_text
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import params, profile_edit, sweeps
from testerkit.ui.pages.sequences.limits_ui import LimitsPage

_RUNS_ONCE = {"test": "The test", "action": "The test", "call": "The sequence"}


class SweepPage(LimitsPage):
    """What the sequence editor's page does with sweeps."""

    new_param: str
    counts: dict[str, Any]
    broken_now: bool
    left: dict[str, list[str]]

    def __init__(self, id: str, root: Any, tab: str, select: str) -> None:
        super().__init__(id, root, tab, select)
        self.sweep_picked: dict[str, str] = {}
        """The swept name the Sweep tab shows, by step; ``""`` is the whole sequence."""

    def _sweep_shown(self, step: str | None) -> SweepShown:
        loops = sweeps.loops(self.sequence, step)
        swept = [s.name for loop in loops for s in loop]
        picked = self.sweep_picked.get(step or "", "")
        if picked not in swept:
            picked = swept[0] if swept else ""
        if step is None:
            declared = [line.name for line in params.sequence_params(self.sequence)]
            names = declared + ([self.new_param] if self.new_param else [])
            empty = "Every step runs once for each of its values."
            nothing = (
                "This sequence has no parameters yet. Add one under Params, then sweep it here."
            )
        else:
            names = [
                line.name for line in params.step_params(self.sequence, step).lines if not line.said
            ]
            what = _RUNS_ONCE[self.sequence.rows[step].kind]
            empty = f"{what} runs once for each of its values."
            nothing = "There is no parameter to sweep."
        return SweepShown(
            loops=loops,
            picked=picked,
            free=[name for name in dict.fromkeys(names) if name not in swept],
            empty=empty,
            nothing=nothing,
        )

    def _sweep_key(self, step: str | None) -> str:
        """What the Sweep tab holds, to draw it anew when that changes."""
        shown = self._sweep_shown(step).model_dump_json()
        if step is None:
            return shown
        return f"{shown}{self.sequence.unread(self.sequence.steps[step], 'sweeps')}"

    def _sweep_add(self, step: str | None, name: str) -> None:
        self.sweep_picked[step or ""] = name
        with self.frame.element:  # what was clicked is rebuilt on the way
            if self._change(lambda e: e.sweep_add(step, name)):
                self.frame.panel.select("swp")

    def _sweep_remove(self, step: str | None, name: str) -> None:
        with self.frame.element:
            if not self._change(lambda e: e.sweep_remove(step, name)) or step is None:
                return
            lines = params.step_params(self.sequence, step).lines
            if any(line.name == name and line.needs for line in lines):
                self.frame.panel.select("in")
                ui.run_javascript(
                    f"document.querySelector('.tk-panel input[aria-label=\"{name}\"]')?.focus()"
                )

    def _sweep_open(self, step: str | None, name: str) -> None:
        """Show the Sweep tab, with the name picked."""
        self.sweep_picked[step or ""] = name
        self.redraw_panel()
        self.frame.panel.select("swp")

    def _sweep_pick(self, step: str | None, name: str) -> None:
        with self.frame.element:
            self.sweep_picked[step or ""] = name
            self.redraw_panel()

    # -- the tab ---------------------------------------------------------------

    def _sweep_panel(self, step: str | None) -> None:
        shown = self._sweep_shown(step)
        if step is not None:
            self._sweeps_unread(step)
        if step is not None and shown.loops and "sweeps" not in self.sequence.steps[step]:
            why("These loops are the test’s own. A change here replaces them for this step.")
        tab = SweepTab(
            shown,
            item=step,
            act=lambda change: self._change(change),
            pick=lambda name: self._sweep_pick(step, name),
            add=lambda name: self._sweep_add(step, name),
            remove=lambda name: self._sweep_remove(step, name),
            head=lambda: self._sweep_head(step, shown),
            counts=lambda: self._sweep_counts(step, shown),
            outer_text=lambda loop: self._sweep_outer(step, shown, loop),
            refused=self.frame.note.refused,
            was=(lambda: self._sweep_was(step)) if self.layer and step else None,
        )
        self.on_panel(tab.sync)
        if step is None:
            box = el("div", "tk-notes")

            def sync() -> None:  # the number of passes is known only after a check
                with redrawn(box):
                    for line in self._sweep_warnings():
                        why(line).classes("tk-warn")

            self.on_panel(sync)

    def _sweeps_unread(self, step: str) -> None:
        """Say that the loops of a step are the code's, which cannot be read."""
        held = self.sequence.steps[step]
        code = self.sequence.layers(held)
        where = self.sequence.unread(held, "sweeps")
        if where is None:
            if code.parametrize or "parametrize" in code.unread:
                said = self.sequence.loops_said(step)
                why(f"Sweep, the test’s parametrize included: {said}")
            return
        why(f"Sweep: {data.unread_words(where)}")
        if "sweeps" not in code.unread:  # only a parametrize, which no entry removes
            return

        def none(editing: data.Editor) -> None:
            editing.sweeps_none(step)

        button("No sweep", lambda: self._change(none), small=True)

    def _sweep_was(self, step: str) -> None:
        """What the sequence sweeps, where the profile of the tab changes it, and the way
        back."""
        base = self.sequence.base
        assert base is not None
        was = base.loops_said(step)
        if was == self.sequence.loops_said(step):
            return
        chip = self.count_of(step, self.sequence.rows[step])
        with el("span", "tk-swwas") as box:
            box.mark("sweep-was")
            old = chip.was if chip and chip.was else was or "no sweep"
            el("s", "tk-mute tk-one", old).props["title"] = was

            def taken(editing: data.Editor) -> None:
                assert isinstance(editing, profile_edit.ProfileEditor)
                editing.take_back_sweeps(step)

            back = lambda: self._change(taken)  # noqa: E731
            with hit("tk-lk", back) as arrow:
                ui.label("↺")
            arrow.props["aria-label"] = "sweeps back to the sequence"
            arrow.props["title"] = "Back to the sequence"

    def count_of(self, name: str, row: data.Row) -> data.Chip | None:
        raise NotImplementedError  # the page's, on a profile's tab

    def _sweep_warnings(self) -> list[str]:
        """What a sweep of the whole sequence costs, and a name of it that no step reads."""
        loops = sweeps.loops(self.sequence, None)
        lines = []
        times = self._passes(len(loops))
        if loops and times is not None:
            said = count_text(times, "time")
            lines.append(f"Every step runs again for each value: {said} in all.")
        for name in (s.name for loop in loops for s in loop):
            used = [u for u in params.users(self.sequence, name) if "whole sequence" not in u]
            if used:
                continue
            own = [
                step
                for step, row in self.sequence.rows.items()
                if row.kind != "prompt"
                and any(s.name == name for loop in sweeps.loops(self.sequence, step) for s in loop)
            ]
            said = f"No step uses {name} yet, so looping over it changes nothing."
            if own:
                said += f" {', '.join(own)} sweeps its own {name}."
            lines.append(said)
        return lines

    def _passes(self, loops: int) -> int | None:
        if self.pending or self.broken_now or not loops:
            return None
        return sweeps.passes(list(self.counts.values()), loops)

    def _sweep_levels(self, step: str | None, shown: SweepShown) -> list[Any]:
        """The counted levels of the item's own loops, outermost first; none while they are
        not known."""
        if self.pending or self.broken_now:
            return []
        count = len(shown.loops)
        if step is None:
            for found in self.counts.values():
                if found.total is not None and len(found.levels) >= count:
                    return found.levels[:count]
            return []
        found = self.counts.get(step)
        if found is None or found.total is None or len(found.levels) < count:
            return []
        return found.levels[len(found.levels) - count :]

    def _sweep_counts(self, step: str | None, shown: SweepShown) -> list[str | None]:
        levels = self._sweep_levels(step, shown)
        if not levels:
            return [None] * len(shown.loops)
        return [
            str(level.count)
            if level.count is not None
            else "/".join(dict.fromkeys(str(v.count) for v in level.shown))
            for level in levels
        ]

    def _sweep_outer(self, step: str | None, shown: SweepShown, loop: int) -> str:
        """The values of a loop that only a check can make, as it writes them."""
        levels = self._sweep_levels(step, shown)
        if not levels:
            return ""
        said = []
        for found in levels[loop].shown:
            outer = ", ".join(f"{k}={v}" for k, v in found.outer.items())
            said.append(f"{found.text} ({outer})" if outer else found.text)
        return "; ".join(said)

    def _sweep_head(self, step: str | None, shown: SweepShown) -> tuple[str, str, bool]:
        """The line above the loops: the count, how it comes about, and whether it is a fault."""
        picked = next(s for loop in shown.loops for s in loop if s.name == shown.picked)
        if picked.problem or (picked.way and picked.values == []):
            return f"Finish {picked.name} below", "", True
        if self.pending:
            return "counting vectors", "", False
        if left := self.left.get(step or ""):
            said = left[0].removeprefix(f"step '{step}': ")
            if not said.startswith("`"):  # a name keeps its own letters
                said = said[:1].upper() + said[1:]
            return unmarked(said), "", True
        count = len(shown.loops)
        if step is not None:
            big, small = sweeps.headline(self.counts.get(step), own=count, broken=self.broken_now)
            return big, small, False
        times = self._passes(count)
        if times is None:
            big, small = sweeps.headline(None, own=count, broken=self.broken_now)
            return big, small, False
        lengths = self._sweep_counts(None, shown)
        how = f"= {' × '.join(str(n) for n in lengths)}" if count > 1 else ""
        return f"{times} vector{'' if times == 1 else 's'}", how, False
