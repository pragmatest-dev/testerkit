"""The tab Compare of the sequence editor."""

from __future__ import annotations

from typing import Any

from nicegui import ui

from testerkit.ui.editor.controls import button
from testerkit.ui.editor.elements import el, hit, why
from testerkit.ui.editor.frame import PanelTab
from testerkit.ui.editor.icons import icon_svg
from testerkit.ui.editor.marks import limit_strip_svg, value_axis_svg
from testerkit.ui.pages.sequences import compare, readings
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences.profile_ui import ProfileView

_HINT = "Select a step to see its layers together. Select a layer to edit it."
# more profiles than this on a phone, and on a wide page, are marks
_FEW, _MANY = 3, 6


class CompareView(ProfileView):
    """What the sequence editor's page does on the tab Compare."""

    def __init__(self, id: str, root: Any, tab: str, select: str, profile: str = "") -> None:
        super().__init__(id, root, tab, select, profile)
        self.columns: list[compare.Column] = []
        self._compared = ""
        """The row whose layers the panel shows."""

    def read_columns(self, files: dict[str, dict[str, Any]]) -> None:
        """Each profile laid over the sequence, as its own tab has it."""
        base = self.sequence
        self.columns = [
            compare.Column(
                name=tab.name,
                sequence=data.Sequence(
                    self.ws,
                    self.id,
                    base.project,
                    layer=tab.name,
                    recorded=self.recorded,
                    files=files,
                    base=base,
                ),
            )
            for tab in self.found_tabs
        ]

    def _state(self) -> compare.State:
        return compare.State(counts=self.counts, pending=self.pending, broken=self.broken_now)

    def compare_lines(self) -> list[compare.Line]:
        columns = self.columns
        if self.answer is not None:
            columns = [self._counted(c) for c in columns]
        state = self._state()
        whole = ", ".join(chip.text for chip in self.whole_chips())
        return compare.lines(self.sequence, columns, state, whole)

    def _counted(self, column: compare.Column) -> compare.Column:
        assert self.answer is not None
        file = self.layer_file("profile", column.name)
        return column.model_copy(
            update={
                "counts": {c.step: c for c in self.answer.vectors.get(file, [])},
                "broken": any(p.file == file for p in self.answer.problems),
            }
        )

    def whole_chips(self) -> tuple[data.Chip, ...]:
        raise NotImplementedError  # the page's, as on the row of the whole sequence

    def set_hint(self) -> None:
        if self.comparing:
            self.frame.note.set_hint(_HINT, "Select a step to see its layers.")
            return
        super().set_hint()

    # -- the panel ----------------------------------------------------------------

    def draw_compare_panel(self, key: str) -> None:
        step = key.partition("|")[2]
        row = self.sequence.rows.get(step)
        columns = [self._counted(c) for c in self.columns] if self.answer else self.columns
        groups = compare.panel(self.sequence, columns, self._state(), step)
        side = self.frame.panel
        if self._compared != key:  # open where a profile changes something
            self._compared = key
            side.active = next(
                (g.key for g in groups if g.changes), groups[0].key if groups else ""
            )
        tabs = [
            PanelTab(key=g.key, label=f"{g.label} {g.changes}" if g.changes else g.label)
            for g in groups
        ]
        bodies = side.show(
            step or "Whole run",
            tabs or [PanelTab(key="prop", label="Properties")],
            icon=row.kind if row else "sequence",
        )

        def follow() -> None:
            """Draw the panel anew when a check has changed what it says."""
            now = [self._counted(c) for c in self.columns] if self.answer else self.columns
            if compare.panel(self.sequence, now, self._state(), step) != groups:
                self.redraw_panel()

        self.on_panel(follow)
        assert side.actions is not None
        with side.actions:
            button("Edit", lambda: self._lead("", step, side.active), small=True)
        if not groups:
            with bodies["prop"]:
                why("Every profile runs this step as the sequence does.")
        for group in groups:
            with bodies[group.key]:
                for block in group.blocks:
                    self._cmp_block(step, block, limits=group.key == "lim")

    def _cmp_block(self, step: str, block: compare.Block, *, limits: bool) -> None:
        with el("div", "tk-lgp"):
            with el("h3", "tk-h3"):
                ui.label(block.heading).classes("inline")
                if block.unit:
                    el("span", "tk-mute ml-1", block.unit)
            if limits:
                self._in_place(step, "tk-lyrs", lambda: self._limit_lines(step, block))
            else:
                scale = [v for line in block.lines for v in line.values]
                for line in block.lines:
                    mark = value_axis_svg(line.values, scale=scale) if line.values else ""
                    self._layer(step, block, line, mark, line.said)
            if block.follow:
                why(block.follow)

    def _limit_lines(self, step: str, block: compare.Block) -> None:
        """The lines of one measurement, with a strip each, on one scale."""
        measure = next(
            (m for m in self.sequence.rows[step].measures if m.name == block.heading), None
        )
        found = []
        past = readings.History()
        if measure is not None:
            past = self._history(step, measure)[1]
        for line in block.lines:
            judged = None
            if line.bound is not None:
                unit = line.bound.unit or (measure.raw_unit if measure else "")
                judged = readings.judge(past, line.bound, unit)
            found.append(judged)
        sides = [v for line in block.lines if line.bound for v in (line.bound.low, line.bound.high)]
        numbers = [v for v in sides if v is not None]
        base = (min(numbers), max(numbers)) if len(set(numbers)) > 1 else None
        for line, judged in zip(block.lines, found, strict=True):
            mark, said = "", ""
            if line.bound is not None and judged is not None:
                bound = line.bound
                mark = limit_strip_svg(bound.low, bound.high, judged.marks, base=base, height=14)
                failing = sum(not u.passes for u in judged.units)
                said = f"{failing} fail" if failing else ""
            self._layer(step, block, line, mark, said, failing=True)

    def _layer(
        self,
        step: str,
        block: compare.Block,
        line: compare.Layer,
        mark: str,
        said: str,
        *,
        failing: bool = False,
    ) -> None:
        go = hit("tk-lyr tk-own-line" if line.profile else "tk-lyr", lambda: None)
        with go as pressed:
            el("span", "tk-one tk-lyr-who", line.who)
            with el("span", "tk-lyr-mark"):
                if mark:
                    ui.html(mark, sanitize=False)
            with el("span", "tk-lyr-words tk-one"):
                if line.words:
                    el("s" if line.struck else "b", "tk-mute" if line.struck else "", line.words)
            el("span", "tk-lyr-said" + (" tk-failing" if failing else " tk-mute"), said)
            if line.note:
                el("span", "tk-mute tk-lyr-note", line.note)
        pressed.mark(f"layer-{block.heading}-{line.who.replace(' ', '-')}")
        pressed.on("click", lambda _: self._lead(line.profile, step, line.to))
        where = line.profile or "the sequence"
        pressed.props["aria-label"] = f"Open {step or 'the whole run'} in {where}"

    def _lead(self, profile: str, step: str, panel_tab: str) -> None:
        """The step on the tab of ``profile``, or on the sequence's, at the tab of the panel
        that sets it."""
        with self.frame.element:  # what was clicked is rebuilt on the way
            if not step:
                panel_tab = {"lim": "prop", "in": "in", "swp": "swp"}.get(panel_tab, "prop")
            self.selected = f"s|{step}" if step else "settings"
            self.frame.panel.active = panel_tab
            key = f"p:{profile}" if profile else "steps"
            self.frame.set_tabs(self.tabs(), key)
            self._tab(key)
            self.frame.panel.open()

    def draw_compare(self) -> None:
        n = len(self.columns)
        classes = "tk-cmp" + (" tk-gt3" if n > _FEW else "") + (" tk-gt6" if n > _MANY else "")
        table = el("div", classes).style(f"--n:{n}")
        table.mark("cmp-table")
        with table:
            with el("div", "tk-cr tk-kh"):
                el("span", "", "Step")
                el("span", "tk-cmp-seq", "Sequence")
                for column in self.columns:
                    with hit("tk-cmp-head", lambda n=column.name: self.open_layer(n)) as head:
                        ui.label(column.name)
                    head.props["title"] = f"Open {column.name}"
            drawn = self.compare_lines()
            self.on_list(lambda: self._follow(drawn))
            self._compare_line(drawn[0], "sequence", "Whole run")
            at = {line.step: line for line in drawn[1:]}
            for section in self.sequence.sections:
                if not section.names:
                    continue
                el("div", "tk-cmp-sec", section.title)
                for name in section.names:
                    self._compare_line(at[name], self.sequence.rows[name].kind, name)

    def _follow(self, drawn: list[compare.Line]) -> None:
        """Draw the table anew when a check has changed what it says."""
        if self.compare_lines() != drawn:
            self._list_key = None
            self.render_list()

    def _compare_line(self, line: compare.Line, icon: str, title: str) -> None:
        key = f"s|{line.step}" if line.step else "settings"
        step = line.step or "settings"
        with self.row(key, "tk-cr tk-same" if line.same else "tk-cr") as row:
            row.mark(f"cmp-row-{step}")
            with hit("tk-nm", lambda: self.pick(key)):
                ui.html(icon_svg(icon, 15), sanitize=False, tag="span")
                el("b", "tk-one", title)
            said = el("span", "tk-cmp-seq tk-one", line.sequence)
            said.mark(f"cmp-{step}-sequence")
            said.props["title"] = line.sequence
            for column, cell in zip(self.columns, line.cells, strict=True):
                tone = " tk-own-cell" if cell.changed else ""
                tone += " tk-warn" if cell.warn else ""
                box = el("span", f"tk-oc{tone}")
                box.mark(f"cmp-{step}-{column.name}")
                box.props["title"] = f"{column.name}: {cell.title}"
                with box:
                    if cell.changed:
                        el("span", "tk-cmp-words tk-one", cell.words)
                        el("span", "tk-cmp-dot", "●")
                    else:
                        el("span", "tk-one tk-faint", cell.words)
