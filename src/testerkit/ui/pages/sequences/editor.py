"""The sequence editor: a sequence's steps on one line each, and what one of them is set to.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. What all editors share is :class:`~testerkit.ui.editor.page.EditorPage`.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from nicegui import ui

from testerkit.api.runner import served_project_root
from testerkit.editing import CheckResult, EditorProblem
from testerkit.execution.sequence import StepVectors, StepWarning
from testerkit.schema_export import FileType
from testerkit.store import scan_sequences
from testerkit.ui.editor import session
from testerkit.ui.editor.addlist import AddGroup, AddItem, AddList, add_sheet
from testerkit.ui.editor.controls import (
    Field,
    button,
    choice,
    number_field,
    picker,
    segmented,
    text_field,
)
from testerkit.ui.editor.drag import Drop, draggable, on_drag, zone, zone_row
from testerkit.ui.editor.elements import el, fold_line, hit, unmarked, why
from testerkit.ui.editor.fit import more_chip
from testerkit.ui.editor.icons import icon_svg
from testerkit.ui.editor.keeping import redrawn
from testerkit.ui.editor.page import open_page
from testerkit.ui.editor.values import UNITS, as_map, count_text, fitted_name, unit_text
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import (
    library,
    params,
    profile_edit,
    profile_layer,
    question,
    sweeps,
)
from testerkit.ui.pages.sequences.compare_ui import CompareView
from testerkit.ui.pages.sequences.kept import Kept
from testerkit.ui.pages.sequences.profile_ui import COMPARE

_GROUPS = {"test": "Tests", "action": "Actions", "call": "Sequences", "prompt": "Operator"}
_RUNS = {"test": "Test", "action": "Action", "call": "Sequence"}
_ADD_TITLE = {"setup": "Add a setup step", "main": "Add a step", "cleanup": "Add a cleanup step"}
_NOTHING = "Nothing in this project matches. A step can only run something that exists."
_SEARCH = "Search tests, actions and sequences"


class SequenceEditorPage(CompareView):
    kind = "sequence"
    folder = "sequences"
    route = "/sequences"
    title = "Sequences"
    hint = "Type in any cell. Paste limits from a spreadsheet. Drag the dots to reorder."
    phone_hint = "Tap a row to set it up."
    new_stem = "new_sequence"
    new_content: dict[str, Any] = {"steps": []}
    new_note = "New sequence. Name the file"
    has_column = True
    checks_on_open = True  # the vector counts and the notes come from the check

    def __init__(
        self, sequence_id: str, root: Path, tab: str, select: str, profile: str = ""
    ) -> None:
        start = COMPARE if tab == COMPARE and not profile else "steps"
        super().__init__(sequence_id, root, start, select, profile)
        self.sequence: data.Sequence
        self.folded: set[str] = set()
        self.counts: dict[str, StepVectors] = {}
        self.broken_now = False
        self.warnings: dict[str, list[str]] = {}
        self.unfilled: dict[str, list[str]] = {}
        """Of the warnings of a step, those that say an argument gets no value."""
        self.left: dict[str, list[str]] = {}
        self.faults: dict[str, dict[str, str]] = {}
        """What the check says of one field of a prompt, by step and field."""
        self.ticked: set[str] = set()
        self.offers: dict[str, library.Offer] = {}
        """What can be added, by ``kind|ref``."""
        self.kept = Kept()
        self.addlist: AddList | None = None
        self.new_param = ""
        """A param typed into "Add a param" that waits for its value."""

    def build(self, files: list[str]) -> None:
        super().build(files)
        on_drag(self._refusals, self._dropped)

    def ready(self) -> None:
        super().ready()
        if self.layer or self.comparing:
            self.set_hint()

    # -- what every editor states ----------------------------------------------

    def file_notes(self) -> list[str]:
        problem = (self.sequence.base or self.sequence).default_problem
        return [problem] if problem else []

    def disk_ids(self) -> set[str]:
        scan = scan_sequences(project_root=self.root)
        return {s.id for s in scan.items if s.id} | {p.id for p in scan.problems if p.id}

    def broken(self) -> list[Any]:
        return [p for p in scan_sequences(project_root=self.root).problems if p.id == self.id]

    def read(self) -> None:
        files = profile_layer.written_profiles(self.ws)
        content = self.ws.content("sequence", self.id)
        project = self.kept.project(self.ws, self.id)
        shown = partial(
            data.Sequence,
            self.ws,
            self.id,
            project,
            recorded=self.recorded,
            content=content,
            files=files,
        )
        whole = shown(
            unwritten=None if self.layer else self.unwritten,
            alone=bool(self.layer) or self.comparing,
        )
        self.read_tabs(files, whole.below)
        self.sequence = (
            shown(layer=self.layer, unwritten=self.unwritten, base=whole) if self.layer else whole
        )
        self.offers = {f"{o.kind}|{o.ref}": o for o in library.offers(self.sequence)}
        self.ticked &= set(self.sequence.steps) if self.editable else set()
        self._keep_saved()
        if self.comparing:
            self.read_columns(files)

    def ask(self) -> CheckResult:
        return self.ws.check()

    def _step(self, label: str | None, files: list[tuple[FileType, str]], said: str) -> None:
        """Undo and redo; a step that an Undo brings back is named."""
        before = set(self.sequence.rows)
        super()._step(label, files, said)
        rows = self.sequence.rows
        back = [name for name in rows if name not in before]
        if label and said.startswith("Took back") and back and len(rows) > len(before):
            text = f"{', '.join(back)} came back"
            for kind, id in files:
                if kind == "profile":
                    text += f". Profile {id} is as before too"
            with self.frame.element:
                self.frame.note.changed(text, undo=False)

    def take(self, answer: CheckResult) -> list[EditorProblem]:
        self.answer = answer
        sequence_file = self.layer_file("sequence", self.id)
        file = self.layer_file("profile", self.layer) if self.layer else sequence_file
        self.counts = {count.step: count for count in answer.vectors.get(file, [])}
        self.base_counts = {count.step: count for count in answer.vectors.get(sequence_file, [])}
        here = [p for p in answer.problems if p.file == file]
        self.broken_now = bool(here)
        self.left, self.warnings, self.faults = {}, {}, {}
        for problem in here:
            step = self.sequence.at(problem.field or "")
            fix = problem.fix or ""
            said = f"{problem.problem.rstrip('.')}. {fix[:1].upper()}{fix[1:]}".strip()
            self.left.setdefault(step, []).append(said)
            field = (problem.field or "").partition(".prompt.")[2].partition(".")[0]
            if field:
                self.faults.setdefault(step, {})[field] = said
        found: dict[str, list[StepWarning]] = {}
        for warning in answer.warnings.get(file, []):
            found.setdefault(warning.step.partition("/")[0], []).append(warning)
        self.warnings = {step: data.short_warnings(step, w) for step, w in found.items()}
        self.unfilled = {
            step: data.short_warnings(step, [x for x in w if x.argument])
            for step, w in found.items()
        }
        return answer.problems

    def description(self) -> str:
        shown = self.sequence.base or self.sequence
        return str(shown.all.get("description") or "")

    def first(self, tab: str) -> str:
        return next((f"s|{name}" for name in self.sequence.rows), "settings")

    def list_key(self) -> Any:
        (self.sequence.base or self.sequence).given_by  # noqa: B018, reads the default profile
        if self.comparing:
            drawn = tuple(line.model_dump_json() for line in self.compare_lines())
            return COMPARE, tuple(c.name for c in self.columns), drawn
        rows = tuple(_shape(row) for row in self.sequence.rows.values())
        order = tuple((key, tuple(names)) for key, names in self.sequence.names.items())
        if not self.editable:
            said = self.whole_said() if not self.sequence.error else ""
            return (self.layer, self.sequence.error, said), rows, tuple(sorted(self.folded))
        return rows, order, tuple(sorted(self.folded)), tuple(sorted(self.ticked))

    def render(self) -> None:
        super().render()
        self._want_recorded()

    def render_panel(self) -> None:
        super().render_panel()
        self._want_recorded()

    def editor(self) -> data.Editor:
        # what is changed on a profile's tab is written into the profile's file
        if self.layer:
            return profile_edit.ProfileEditor(self.sequence)
        return data.Editor(self.sequence)

    def named_by(self, id: str) -> list[str]:
        return self.sequence.project.named_by(id)

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        name = self.sequence.at(problem.field or "")
        return self.tab, f"s|{name}" if name else "settings", name

    # -- the list --------------------------------------------------------------

    def draw_list(self) -> None:
        if self.comparing:
            self.draw_compare()
            return
        if self.sequence.error:
            self.layer_error()
            return
        if self.ticked:
            self._bar()
        with el("div", "tk-kt tk-steps"):
            with el("div", "tk-kh"):
                for text, classes in (
                    ("", ""),
                    ("Step", ""),
                    ("Measures", ""),
                    ("Low", "tk-r"),
                    ("High", "tk-r"),
                    ("Unit", ""),
                    ("With", ""),
                ):
                    el("span", classes, text)
            self._whole_row()
            if not self.sequence.rows:  # no sections until there is a step
                if self.editable:
                    self._empty()
                return
            for section in self.sequence.sections:
                folded = section.key in self.folded
                note = str(len(section.names))
                if folded:
                    note = ", ".join(section.names)
                elif section.key == "cleanup":
                    note += ", always runs"
                fold_line(
                    section.title,
                    note,
                    folded,
                    lambda k=section.key: self._fold(k),
                    add=(lambda k=section.key: self._add_to(k)) if self.editable else None,
                )
                if not folded:
                    box = el("div", "tk-zone")
                    with zone(box, section.key) if self.editable else box:
                        for name in section.names:
                            self._step_row(self.sequence.rows[name])

    def _empty(self) -> None:
        with zone(el("div", "tk-first"), "main"):
            with el("h3"):
                ui.label("Start with what you want to check")
            with el("p", "tk-mute"):
                ui.label("Drag a test here from the list, or press the button.").classes(
                    "tk-with-column"
                )
                ui.label(" TesterKit asks for whatever that test needs.").classes("inline")
            button("+ Add the first step", lambda: self._add_to("main"), primary=True)

    def _bar(self) -> None:
        """What can be done to all the ticked steps at once."""
        with el("div", "tk-selbar"):
            el("b", "", f"{len(self.ticked)} selected")
            button("Duplicate", self._duplicate, small=True)
            button("Skip", self._skip, small=True)
            button("Delete", lambda: self._delete(self._picked()), small=True)
            el("span", "tk-mute", "Retry")
            with el("div", "tk-seg"):
                for value, text in (("0", "none"), ("1", "1"), ("2", "2"), ("3", "3")):
                    with hit("", lambda v=value: self._retry(v)) as one:
                        ui.label(text)
                    one.props["aria-label"] = f"Retry {text}"
            el("span", "tk-sp")
            button("Clear", self._clear, ghost=True, small=True)

    # -- adding, moving, copying, deleting and renaming -------------------------

    def draw_column(self) -> None:
        self._column_box = el("div", "tk-colbox")
        self._column_of = None
        self.sync_column()

    def sync_column(self) -> None:
        if self._column_box is None:
            return
        if self.comparing:  # the table takes the whole width beside the panel
            self.frame.element.classes(remove="tk-has-column")
            return
        self.frame.element.classes(add="tk-has-column")
        if self.layer or self._column_of != "":
            self._column_of = self.layer
            self.addlist = None
            with redrawn(self._column_box):
                if self.layer:
                    with el("div", "tk-chg-top"):
                        self.changes_head()
                    self.draw_changes()
                else:
                    el("h2", "", "Add to the sequence")
                    self.addlist = AddList(self._find, self._add, nothing=_NOTHING, drag=True)
        elif self.addlist is not None:
            self.addlist.refresh()

    def _find(self, query: str) -> list[AddGroup]:
        found = library.matching(list(self.offers.values()), query)
        return [
            AddGroup(
                title=title,
                items=[
                    AddItem(
                        token=f"{o.kind}|{o.ref}",
                        icon=o.kind,
                        name=o.name,
                        doc=o.doc,
                        note="" if not o.used else "used" if o.used == 1 else f"used {o.used}×",
                    )
                    for o in found
                    if o.kind == kind
                ],
            )
            for kind, title in _GROUPS.items()
        ]

    def _add_to(self, section: str) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            add_sheet(
                _ADD_TITLE[section],
                self._find,
                lambda token: self._add(token, section),
                nothing=_NOTHING,
                placeholder=_SEARCH,
            )

    def _add(self, token: str, section: str | None = None, index: int | None = None) -> None:
        offer = self.offers[token]
        after = self.selection().partition("|")[2] or None

        def change(editing: data.Editor) -> str:
            name = editing.add(offer, section=section, after=after, index=index)
            self.selected = f"s|{name}"
            return name

        with self.frame.element:  # what was clicked is rebuilt on the way
            if name := self.apply(change):
                row = self.sequence.rows[name]
                if row.section in self.folded:
                    self._fold(row.section)
                self.frame.panel.open()
                if index is None:  # added by a click or a key, not dropped
                    self.focus_row()

    def _refusals(self, token: str) -> dict[str, str]:
        kind, _, name = token.partition("|")
        if kind != "step" or name not in self.sequence.steps:
            return {}
        editing = self.editor()
        return {
            f"{section}|{index}": reason
            for section, names in self.sequence.names.items()
            for index in range(len(names) + 1)
            if (reason := editing.refusal(name, section, index))
        }

    def _dropped(self, drop: Drop) -> None:
        kind, _, name = drop.token.partition("|")
        if kind != "step":
            self._add(drop.token, drop.zone, drop.index)
        elif name in self.sequence.steps:
            self._move(name, lambda editing: editing.move(name, drop.zone, drop.index))

    def _move(self, name: str, how: Any) -> None:
        def change(editing: data.Editor) -> None:
            self.selected = f"s|{name}"
            how(editing)

        self.apply(change)
        section = self.sequence.rows[name].section
        if section in self.folded:
            self._fold(section)

    def _rename(self, name: str, text: str) -> None:
        if name not in self.sequence.steps:
            return

        def change(editing: data.Editor) -> str:
            new = editing.rename(name, text)
            if name in self.ticked:
                self.ticked = self.ticked - {name} | {new}
            return new

        if self.apply(change, follow=lambda new: f"s|{new}") in (None, name):
            self.redraw_panel()  # put the old name back in the title

    def _swap(self, name: str, token: str) -> None:
        if offer := self.offers.get(token):
            self.apply(lambda e: e.swap(name, offer))

    def _picked(self) -> list[str]:
        """The ticked steps, in running order."""
        return [name for name in self.sequence.rows if name in self.ticked]

    def _tick(self, name: str) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            self.ticked ^= {name}
            self.render_list()

    def _clear(self) -> None:
        with self.frame.element:
            self.ticked = set()
            self.render_list()

    def _duplicate(self) -> None:
        def change(editing: data.Editor) -> None:
            copies = editing.duplicate(self._picked())
            self.selected = f"s|{copies[-1]}"
            self.ticked = set()

        self.apply(change)
        self.focus_row()

    def _skip(self) -> None:
        self.apply(lambda e: e.skip(self._picked()))

    def _retry(self, value: str) -> None:
        self.apply(lambda e: e.retry_all(self._picked(), value))

    def _delete(self, names: list[str]) -> None:
        names = [n for n in names if n in self.sequence.steps]
        if not names:
            return
        order = list(self.sequence.rows)
        left = [n for n in order if n not in names]
        at = order.index(names[0])

        def change(editing: data.Editor) -> bool:
            editing.delete(names)
            self.selected = f"s|{left[min(at, len(left) - 1)]}" if left else "settings"
            self.ticked -= set(names)
            return True

        if self.apply(change):
            self.frame.panel.close()
            self.focus_row()

    def _fold(self, key: str) -> None:
        self.folded ^= {key}
        self.render_list()

    def whole_chips(self) -> tuple[data.Chip, ...]:
        """The chips of the row of the whole sequence."""
        found = self.sequence.all
        chips = []
        if found.get("params"):
            chips.append(count_text(len(found["params"]), "param"))
        said = [data.Chip(text=text) for text in chips]
        loops = found.get("sweeps") or []
        if loops:  # how often is known only after a check
            times = self._passes(len(loops))
            names = ", ".join(name for loop in loops for name in loop)
            title = f"Every step runs again for each value of {names}"
            said.insert(0, data.Chip(text=f"repeats × {times or '?'}", title=title, tone="act"))
        return tuple(said)

    def _name(self, key: str, icon: str, text: str) -> None:
        with hit("tk-nm", lambda: self.pick(key)):
            ui.html(icon_svg(icon, 15), sanitize=False, tag="span")
            el("b", "tk-one", text)

    def _whole_row(self) -> None:
        with self.row("settings", "tk-whole"):
            el("span", "tk-pickc")
            said = "Whole sequence" if self.editable else "Whole run"
            self._name("settings", "sequence", said)
            el(
                "span",
                "tk-hp tk-col tk-span tk-one tk-mute",
                "" if self.editable else self.whole_said(),
            )
            self._marks("", lambda: None)

    def _step_row(self, row: data.Row) -> None:
        key = f"s|{row.name}"
        classes = ["tk-skipped" if row.skipped else "", "tk-many" if len(row.measures) > 1 else ""]
        with self.row(key, " ".join(classes)) as line:
            if not self.editable:
                line.classes("tk-layered")
                self._mark_changed(row.name, line)
            if self.editable:
                zone_row(line)
                self._pick_cell(row.name)
            else:
                el("span", "tk-pickc")
            self._name(key, row.kind, row.name)
            if row.no_limits:
                el("span", "tk-hp tk-col tk-nothing", row.no_limits)
            elif row.measures:
                self._measure_cells(row.name, key, 0)
            else:
                self._no_measure_cells(row.name, key)
            self._marks(row.name, lambda: self.sequence.rows[row.name], line)
            for index in range(1, len(row.measures)):  # a line each, under the step's name
                el("span", "tk-hp")
                el("span", "tk-hp")
                self._measure_cells(row.name, key, index)
                el("span", "tk-hp tk-col")

    def _mark_changed(self, name: str, line: ui.element) -> None:
        """Keep the row marked while the profile changes the step."""

        def sync() -> None:
            changed = name in self.changed_steps()
            line.classes(add="tk-changed") if changed else line.classes(remove="tk-changed")

        self.on_list(sync)

    def _pick_cell(self, name: str) -> None:
        """The handle to drag the step by, and its tick box."""
        with el("span", "tk-pickc"):
            grip = el("span", "tk-grip")
            with grip:
                ui.html(icon_svg("grip", 14), sanitize=False, tag="span")
            grip.props["title"] = "Drag to move"
            draggable(grip, f"step|{name}", name)
            box = ui.element("input").classes("tk-tick")
            box.props["type"] = "checkbox"
            box.props["aria-label"] = f"Select {name}"
            if name in self.ticked:
                box.props["checked"] = True
            box.on("change", lambda _: self._tick(name), args=[])

    def _marks(
        self,
        name: str,
        row: Callable[[], data.Row | None],
        line: ui.element | None = None,
    ) -> None:
        """The last column of a row, which also says what the check found; on a narrow screen
        a few words in its place."""
        wide = el("span", "tk-hp tk-col tk-with tk-fit")
        narrow = el("span", "tk-ph")
        drawn: list[object] = []

        def sync() -> None:
            found = self._found(name)
            now = row()
            chips = self.whole_chips() if now is None else tuple(now.chips)
            summary = data.summary(now) if now else ", ".join(c.text for c in chips) or "settings"
            if line is not None:
                todo = bool(self.left.get(name))
                line.classes(add="tk-todo") if todo else line.classes(remove="tk-todo")
            if now is not None and not self.editable and (was := self.base_row(name)):
                chips = tuple(data.layer_chips(was, now))
            own = self.sequence.own_line(name) if self.editable else ""
            shows = (found, chips, summary, own, now.measures if now else [])
            if drawn == [shows]:  # most rows: a change is in one of them
                return
            drawn[:] = [shows]
            wide.classes(remove="tk-has-own tk-long-own")
            if own:  # a line that names two fields takes both lines of the row
                wide.classes(add="tk-has-own tk-long-own" if "," in own else "tk-has-own")
            with redrawn(wide):
                # first, as a row drops chips from its end
                if self.editable:
                    self._own_chip(name)
                for c in [*found, *chips]:
                    self._chip(c)
                more_chip()
            with redrawn(narrow):
                if found:
                    el("span", f"tk-chip tk-{found[0].tone}", found[0].text)
                if self.editable:
                    self._own_chip(name)
                if summary:
                    measures = now.measures if now else []
                    blue = len(measures) == 1 and measures[0].shade == "part"
                    el("span", "tk-from-part" if blue else "tk-mute", summary)
                el("span", "tk-chev tk-mute", "▾")

        self.on_list(sync)

    def _chip(self, shown: data.Chip) -> None:
        chip = el("span", f"tk-chip tk-{shown.tone}")
        chip.props["title"] = unmarked(shown.title or shown.text)
        if short := data.short_chip(shown.text):
            chip.props["data-short"] = short
        with chip:
            if shown.was:
                # a count says its unit once, so that both numbers fit
                was = shown.was.partition(" ")[0] if shown.key == "count" else shown.was
                el("s", "tk-mute", was)
            el("span", "", shown.text)

    def _own_chip(self, name: str) -> None:
        """Where the default profile changes a step, the way to its tab."""
        if line := self.sequence.own_line(name):
            profile = self.sequence.default_profile[0]
            with hit("tk-lk tk-own", lambda: self.open_layer(profile)):
                ui.label(f"{line} ›")

    def _found(self, name: str) -> list[data.Chip]:
        """What the check says of a row, as chips. The most important come first: a row drops
        chips from its end."""
        found = []

        def note(text: str, title: str) -> None:
            found.append(data.Chip(text=text, tone="warn", title=title))

        if left := self.left.get(name):
            note(f"{count_text(len(left), 'thing')} left", " ".join(left))
        row = self.sequence.rows.get(name)
        unknown = [m.unknown for m in row.measures if m.unknown] if row else []
        if unfilled := self.unfilled.get(name):
            note("needs a value", " ".join(unfilled))
        warned = [w for w in self.warnings.get(name, []) if w not in (unfilled or [])]
        if notes := [*warned, *unknown]:
            note(count_text(len(notes), "note"), " ".join(notes))
        if row is not None and not self.editable:
            if counted := self.count_of(name, row):
                found.append(counted)
        elif row is not None:
            said = data.count_chip(
                self.counts.get(name),
                loops=row.loops,
                pending=self.pending,
                broken=self.broken_now,
            )
            if said:
                found.append(data.Chip(text=said[0], tone=said[1]))
        return found

    # -- picking ---------------------------------------------------------------

    def selection(self) -> str:
        kind, _, name = self.selected.partition("|")
        if kind == "s" and name in self.sequence.rows:
            return self.selected
        return "settings"

    def panel_key(self, key: str) -> Any:
        name = key.partition("|")[2] or None
        sequence = self.sequence
        if self.comparing:
            step = name or ""
            drawn = tuple(line.model_dump_json() for line in self.compare_lines())
            files = tuple(c.sequence.laid.written.__repr__() for c in self.columns)
            return COMPARE, self.past.get(step), drawn, files, self.answer is None
        if name is None and not self.editable:
            return (self.layer, self._profile_text(), str(sequence.all), self.answer is None)
        if name is None:
            found = sequence.all
            return (
                self.id,
                tuple(found.get("roles") or []),
                str(found.get("parts")),
                tuple(p.id for p in sequence.project.parts),
                str(found.get("reserve")),
                tuple(sequence.also(None)),
                tuple(sequence.project.roles),
                tuple(line.model_dump_json() for line in params.sequence_params(sequence)),
                tuple(params.suggested(sequence)),
                self.new_param,
                self._sweep_key(None),
            )
        step = sequence.steps[name]
        asked = sequence.rows[name].kind == "prompt"
        layer = ()
        if not self.editable:
            entry = self.sequence.laid.written.get("steps", {})
            layer = (self.layer, str(entry.get(name)), self.answer is None)
        return (
            layer,
            sequence.rows[name].model_dump_json(),
            tuple(sorted(self.recorded.get(name, set()))),
            tuple(sequence.project.specs),
            question.question_of(sequence, name).model_dump_json() if asked else "",
            params.step_params(sequence, name).model_dump_json(),
            self._sweep_key(name) if self._sweeps_of(sequence.rows[name]) else "",
            tuple(as_map(sequence.all.get("params"))),
            str(sequence.names),
            tuple((o.kind, o.ref, o.listed) for o in self.offers.values()),
            str(step.get("requires")),
            str(step.get("connections")),
            tuple(sequence.earlier(name)),
            tuple(sequence.also(name)),
            tuple(sequence.project.connections),
        )

    def _profile_text(self) -> str:
        return self.ws.text("profile", self.layer) if not self.sequence.error else ""

    def _sweeps_of(self, row: data.Row) -> bool:
        """Whether a step has a Sweep tab: it has a param to sweep, or sweeps one."""
        if row.kind == "prompt":
            return False
        lines = params.step_params(self.sequence, row.name).lines
        return any(not line.said for line in lines) or bool(sweeps.loops(self.sequence, row.name))

    def draw_panel(self, key: str) -> None:
        if self.comparing:
            self.draw_compare_panel(key)
            return
        layer = self.layer
        if layer and self.sequence.error:
            self.broken_panel()
            return
        name = key.partition("|")[2]
        if layer and not name:
            self.draw_run()
            return
        if name:
            row = self.sequence.rows[name]
            tabs = [("in", "Prompt" if row.kind == "prompt" else "Params")]
            before = self.base_row(name)
            if self._sweeps_of(row) or (layer and before is not None and before.loops):
                tabs.append(("swp", "Sweep"))
            if row.kind == "test":
                tabs += [("lim", "Limits"), ("hist", "History")]
            bodies = self.show(
                name,
                [*tabs, ("prop", "Properties")],
                row.kind,
                None if layer else lambda text: self._rename(name, text),
            )
            if layer:
                self._reset_button(name)
            else:
                self._panel_buttons(name)
            with bodies["in"]:
                if row.kind == "prompt":
                    self._question_panel(row)
                else:
                    self._params_panel(row)
            if "swp" in bodies:
                with bodies["swp"]:
                    self._sweep_panel(name)
            if "lim" in bodies:
                with bodies["lim"]:
                    self._limits_panel(row)
            if "hist" in bodies:
                with bodies["hist"]:
                    self._history_panel(row)
            with bodies["prop"]:
                self._step_panel(row)
        else:
            tabs = [("in", "Params"), ("swp", "Sweep"), ("prop", "Properties")]
            bodies = self.show("Whole sequence", tabs, "sequence", None)
            with bodies["in"]:
                self._shared_panel()
            with bodies["swp"]:
                self._sweep_panel(None)
            with bodies["prop"]:
                self._sequence_panel()
        if layer:
            with bodies["yaml"]:
                self._entry_yaml(name)
            return
        self.yaml_view(
            bodies["yaml"],
            lambda text: sweeps.step_lines(text, name) if name else range(0),
        )

    def _panel_buttons(self, name: str) -> None:
        order = list(self.sequence.rows)
        section = self.sequence.rows[name].section
        first = order[0] == name and section == "setup"
        last = order[-1] == name and section == "cleanup"
        assert self.frame.panel.actions is not None
        with self.frame.panel.actions:
            for by, icon, label, off in (
                (-1, "up", "Move up", first),
                (1, "down", "Move down", last),
            ):
                arrow = button(
                    icon=icon,
                    label=label,
                    on_click=lambda _, by=by: self._move(name, lambda e: e.step(name, by)),
                    ghost=True,
                    small=True,
                )
                arrow.set_enabled(not off)
        self.delete_button("Delete", lambda: self._delete([name]))

    def _reset_button(self, name: str) -> None:
        """Everything the profile states of a step, taken back."""
        if name not in self.sequence.laid.written.get("steps", {}):
            return
        assert self.frame.panel.actions is not None
        with self.frame.panel.actions:
            back = button("↺ All", lambda: self.take_back(name), ghost=True, small=True)
        back.props["title"] = "Everything in this step back to the sequence"

    def _runs(self, row: data.Row) -> None:
        """What the step runs, to pick another."""
        kind = row.kind
        ref = f"sequences/{row.runs}.yaml" if kind == "call" else row.runs
        token = f"{kind}|{row.runs}"
        offered = [
            o for key, o in self.offers.items() if o.kind != "prompt" and (o.listed or key == token)
        ]
        names = [o.name for o in offered]
        options = {}
        for o in offered:
            name = o.name
            if names.count(name) > 1:
                name += f" in {o.ref.partition('::')[0]}"
            suffix = {"test": "", "action": " (action)", "call": " (sequence)"}[o.kind]
            options[f"{o.kind}|{o.ref}"] = name + suffix
        options.setdefault(token, row.runs)
        if not self.layer:  # a profile cannot replace what a step runs
            choice(_RUNS[kind], token, options, lambda value: self._swap(row.name, value))
        why(ref).classes("tk-mono")

    def _notes(self, name: str, *, at_fields: bool = True) -> None:
        """What the check says of the item, above its fields. Without ``at_fields``, not what
        is said at one of them."""
        if self.editable and self.sequence.own_line(name):
            self._own_chip(name)
        box = el("div", "tk-notes")

        def sync() -> None:
            below = [] if at_fields else list(self.faults.get(name, {}).values())
            with redrawn(box):
                for text in [*self.left.get(name, []), *self.warnings.get(name, [])]:
                    if text not in below:
                        why(text).classes("tk-warn")

        self.on_panel(sync)
        if self.layer and name:
            if knock := self.sequence.knock_on.get(name):
                why(f"Skipped: {knock}.")

    def _ask_unit(self, step: str, unit: str) -> None:
        if not self.apply(lambda e: e.ask_unit(step, unit)):
            self.redraw_panel()  # refused: the dropdown shows what the file has again

    def _was(self, name: str | None, key: str, entry: str = "") -> None:
        """On a profile's tab, the arrow back under a field the profile states."""
        if self.layer:
            self.was_line(name or "", key, entry)

    def _options(self, name: str | None, key: str) -> tuple[str, dict[str, str]]:
        """What a dropdown holds. In a profile it holds the value in force: picking the
        sequence's takes the profile's back."""
        if not self.layer or name is None:
            return data.options(self.sequence, name, key)
        base = self.sequence.base
        assert base is not None
        written = self.sequence.laid.written
        step = self.sequence.steps[name]
        if key == "retry":
            if self.sequence.unread(step, "retry") is not None:
                return "", {"": data.unread_words(""), "0": "no", "1": "1", "2": "2", "3": "3"}
            times = str(self.sequence.retry_of(step)[0].get("max_retries") or 0)
            offered = {"0": "no", "1": "1", "2": "2", "3": "3"}
            offered.setdefault(times, times)
            return times, offered
        offered = {"continue": "continue", "stop": "stop"}
        if key in step and step[key] is None:
            return "null", {**offered, "null": "none"}
        above = written.get(key) or base.all.get(key) or profile_layer.DEFAULTS[key]
        return str(step.get(key) or above), offered

    def _choice(self, label: str, name: str | None, key: str) -> None:
        def changed(value: str) -> None:
            if key == "retry":
                self.apply(lambda e: e.retry(name, value))
            else:
                self.apply(lambda e: e.set(name, key, value))

        value, offered = self._options(name, key)
        select = choice(label, value, offered, changed)

        def sync() -> None:
            now, options = self._options(name, key)
            if select.options != options or select.value != now:
                select.options = options
                select.value = now
                select.update()

        self.on_panel(sync)

    def _held(self, name: str | None) -> dict[str, Any]:
        return self.sequence.all if name is None else self.sequence.steps[name]

    def _text(self, label: str, name: str | None, key: str, placeholder: str) -> None:
        def text() -> str:
            value = self._held(name).get(key)
            if key == "skip" and value is True:
                return "true"
            return value if isinstance(value, str) else ""

        field = text_field(
            label,
            text(),
            lambda v: self.apply(lambda e: e.set(name, key, v)),
            placeholder=placeholder,
        )
        self.on_panel(lambda: field.set_value(text()))
        self._was(name, key)

    def _timeout(self, name: str | None) -> None:
        def value() -> float | None:
            found = self._held(name).get("timeout_seconds")
            return found if isinstance(found, int | float) else None

        def typed(number: float | None) -> None:
            whole = int(number) if number is not None and number.is_integer() else number
            self.apply(lambda e: e.set(name, "timeout_seconds", whole))

        unset = "none"
        if name is None:
            label = "Timeout for the whole sequence, s"
        elif self.sequence.rows[name].kind == "call":
            label = "Timeout, s per pass"
            unset = params.called_limit(self.sequence, name) or unset
        else:
            label = "Timeout, s per vector"
        field = number_field(label, value(), typed, self.frame.note.refused, placeholder=unset)
        self.on_panel(lambda: field.set_value(value()))
        self._was(name, "timeout_seconds")

    def _settings_of(self, name: str | None) -> None:
        with el("div", "tk-row2"):
            for label, key in (("On fail", "on_fail"), ("On error", "on_error")):
                with el("div", "tk-wasat"):
                    self._choice(label, name, key)
                    self._was(name, key)

    def _step_panel(self, row: data.Row) -> None:
        name, step = row.name, self.sequence.steps[row.name]
        self._notes(name)
        cleanup = row.section == "cleanup"
        code = row.kind in ("test", "action")
        if not cleanup:
            needs = [str(n) for n in step.get("requires") or []]
            earlier = self.sequence.earlier(name)
            if needs or earlier:
                with el("div", "tk-wasat"):
                    picker(
                        "Needs",
                        needs,
                        earlier,
                        lambda names: self.apply(lambda e: e.listed(name, "requires", names)),
                        none="nothing",
                    )
                    self._was(name, "requires")
            self._settings_of(name)
        if code:
            with el("div", "tk-row2"):
                with el("div", "tk-wasat"):
                    self._choice("Retry", name, "retry")
                    if at := self.sequence.unread(step, "retry"):
                        why(at)
                    elif note := data.retry_note(self.sequence, name):
                        why(note)
                    self._was(name, "retry")
                with el("div", "tk-wasat"):
                    self._timeout(name)
            connections, from_code = self.sequence.connections_of(step)
            where = self.sequence.unread(step, "connections")
            if not isinstance(connections, dict):
                chosen = [str(c) for c in connections or []]
                known = self.sequence.project.connections
                with el("div", "tk-wasat"):
                    picker(
                        f"Connections ({data.TEST_CODE})"
                        if from_code and where is None
                        else "Connections",
                        chosen,
                        known,
                        lambda names: self.apply(lambda e: e.listed(name, "connections", names)),
                        none="chosen by the test" if where is None else data.unread_words(where),
                        unknown=[c for c in chosen if c not in known],
                    )
                    if where is not None:
                        button(
                            "No connections",
                            lambda: self.apply(lambda e: e.listed(name, "connections", [])),
                            small=True,
                        )
                    self._was(name, "connections")
        if row.kind == "call":
            with el("div", "tk-wasat"):
                self._timeout(name)
        with el("div", "tk-row2"):
            with el("div", "tk-wasat"):
                self._text("Skip reason", name, "skip", "not skipped")
            with el("div", "tk-wasat"):
                self._text("Description", name, "description", "optional")
        self._run_anyway(name)
        self._also(name)

    def _run_anyway(self, name: str) -> None:
        """For a step the sequence skips and this profile does not yet run."""
        base = self.sequence.base
        if self.layer and base is not None and base.steps[name].get("skip"):
            if self.sequence.steps[name].get("skip"):
                button(
                    "Run it in this profile",
                    lambda: self.apply(lambda e: e.set(name, "skip", False)),
                    small=True,
                )

    # -- questions -------------------------------------------------------------

    def _question_panel(self, row: data.Row) -> None:
        name = row.name
        asked = question.question_of(self.sequence, name)
        self._notes(name, at_fields=False)

        def field_of(key: str, field: Field | None, needed: bool) -> None:
            """Mark the field when something is missing, and say what the check says of it."""
            line = el("div", "tk-notes")

            def sync() -> None:
                found = self.faults.get(name, {}).get(key)
                if field is not None:
                    field.set_needed(needed or found is not None)
                with redrawn(line):
                    if found:
                        why(found).classes("tk-warn")

            self.on_panel(sync)

        text = text_field(
            "Prompt",
            asked.message,
            lambda v: self.apply(lambda e: e.ask_text(name, v)),
            placeholder="What should the operator do?",
            bare=True,
            lines="\n" in asked.message,
        )
        field_of("message", text, not asked.message.strip())
        segmented(
            "Answer",
            asked.kind,
            question.KINDS,
            lambda kind: self.apply(lambda e: e.ask_kind(name, kind)),
            bare=True,
        )
        if asked.kind == "choice":
            choices = text_field(
                "Choices",
                asked.choices_text,
                lambda v: self.apply(lambda e: e.ask_choices(name, v)),
                placeholder="green, amber, off",
            )
            field_of("choices", choices, not asked.choices)
        if asked.kind in ("confirm", "text"):
            why(asked.judged_text or "Recorded, not judged.")
            field_of("limit", None, False)
            self._was(name, "prompt")
            return
        with el("div", "tk-row2"):
            if asked.kind == "number":
                units = {"": "none", **{u: unit_text(u) for u in UNITS}}
                choice("Unit", asked.unit, units, lambda u: self._ask_unit(name, u))
            if asked.editable:
                segmented(
                    "Judge it?",
                    "yes" if asked.judged else "no",
                    {"no": "No", "yes": "Yes"},
                    lambda v: self.apply(lambda e: e.ask_judged(name, v == "yes")),
                )
            if asked.editable and asked.judged and asked.kind == "choice":
                choice(
                    "Right answer",
                    asked.right,
                    {"": "Pick one", **{c: c for c in asked.choices}},
                    lambda c: self.apply(lambda e: e.ask_right(name, c)),
                    needed=not asked.right,
                )
        if not asked.editable:
            why(asked.judged_text)
        bounds: list[Field] = []
        if asked.editable and asked.judged and asked.kind == "number":
            with el("div", "tk-row2"):
                for side, label, value in (("low", "Low", asked.low), ("high", "High", asked.high)):
                    bounds.append(
                        number_field(
                            label,
                            value,
                            lambda v, side=side: self.apply(lambda e: e.ask_bound(name, side, v)),
                            self.frame.note.refused,
                        )
                    )
        empty = asked.low is None and asked.high is None
        field_of("limit", None, False)
        self._was(name, "prompt")

        def mark() -> None:
            for field in bounds:
                field.set_needed(empty or "limit" in self.faults.get(name, {}))

        self.on_panel(mark)

    # -- params ----------------------------------------------------------------

    def _params_panel(self, row: data.Row) -> None:
        name = row.name
        self._notes(name)
        with el("div", "tk-runs"):
            self._runs(row)
        found = params.step_params(self.sequence, name)
        if found.note:
            why(found.note)
        for line in found.lines:
            self._param_line(name, line)
        if not found.lines and not found.note:
            what = {"call": "called sequence", "action": "action"}.get(row.kind, "test")
            why(f"This {what} takes no params.")
        elif offered := params.offering(found.lines):
            why(offered)

    def _sweep_link(self, step: str | None, name: str, swept: bool) -> None:
        """The way from a param to its sweep."""
        said = "swept ›" if swept else "sweep ›"

        def go() -> None:
            (self._sweep_open if swept else self._sweep_add)(step, name)

        with hit("tk-lk tk-swl", go) as link:
            ui.label(said)
        link.props["aria-label"] = f"{name} is swept. Open the sweep" if swept else f"Sweep {name}"

    def _param_line(self, step: str, line: params.ParamLine) -> None:
        layer = self.layer
        sweepable = not line.said
        with el("div", "tk-arg tk-swable" if sweepable else "tk-arg"):
            with el("span", "tk-argname"):
                el("b", "", line.name)
                if line.reset and not layer:
                    remove = bool(line.note)
                    said = "remove" if remove else "set back"
                    with hit("tk-lk", lambda: self._param(step, line.name, "")) as back:
                        ui.label("× remove" if remove else "↺ default")
                    back.props["aria-label"] = f"{line.name}: {said}"
                self._was(step, "params", line.name)
            if line.swept:
                el("span")
            elif line.said:
                el("span", "tk-mute", line.said)
            else:
                field = text_field(
                    line.name,
                    line.text,
                    lambda text: self._param(step, line.name, text),
                    placeholder=f"default {line.default}" if line.default else "",
                    needed=line.needs,
                    bare=True,
                    offers=line.offers,
                )
                if line.linked:
                    field.element.classes("tk-ref")
            if sweepable:
                self._sweep_link(step, line.name, line.swept)
        if line.note:
            why(line.note).classes("tk-warn")

    def _param(self, step: str | None, name: str, text: str) -> bool:
        """Set a param; ``False`` when what was typed is refused."""

        def change(editing: data.Editor) -> bool:
            editing.param(step, name, text)
            return True

        before = self._profile_text() if self.layer else ""
        done = bool(self.apply(change))
        if self.layer and done and before == self._profile_text():
            self.redraw_panel()  # nothing was written: put the value in force back
        return done

    def _shared_panel(self) -> None:
        """The params of the whole sequence."""
        self._notes("")
        lines = params.sequence_params(self.sequence)
        if self.new_param in [line.name for line in lines]:
            self.new_param = ""
        if self.new_param:
            swept = any(
                s.name == self.new_param for loop in sweeps.loops(self.sequence, None) for s in loop
            )
            lines.append(params.ParamLine(name=self.new_param, needs=True, swept=swept))
        if not lines:
            why("Values that several steps share. Add one, then a step can use it.")
        for line in lines:
            with el("div", "tk-arg tk-swable"):
                with el("span", "tk-argname"):
                    el("b", "", line.name)
                text_field(
                    line.name,
                    line.text,
                    lambda text, n=line.name: self._param(None, n, text),
                    needed=line.needs and not line.swept,
                    bare=True,
                )
                self._sweep_link(None, line.name, line.swept)
            with el("div", "tk-ub"):
                used = ", ".join(line.used_by)
                said = f"is used by {used}" if used else "is not used by any step yet"
                el("span", "tk-mute", f"{line.name} {said}")
                remove = button(
                    "Remove",
                    lambda _, n=line.name: self._remove_param(n),
                    ghost=True,
                    small=True,
                )
                remove.props["aria-label"] = f"Remove {line.name}"
        with el("div", "tk-arg-add"):
            text_field(
                "Add a param",
                "",
                self._add_param,
                placeholder="+ Add a param",
                bare=True,
                suggest=params.suggested(self.sequence),
            )

    def _add_param(self, text: str) -> bool:
        """Add the param typed. The field is emptied either way."""
        if not text.strip():
            return False

        def change(editing: data.Editor) -> str:
            if not editing.add_param(text):
                self.new_param = fitted_name(text)
            return "added"

        with self.frame.element:  # what was typed in is rebuilt on the way
            if self.apply(change):
                self.redraw_panel()
        return False

    def _remove_param(self, name: str) -> None:
        with self.frame.element:
            if name == self.new_param:
                self.new_param = ""
                self.redraw_panel()
            else:
                self.apply(lambda e: e.remove_param(name))

    def _sequence_panel(self) -> None:
        self._notes("")
        found = self.sequence.all
        with el("div", "tk-row2"):
            text_field("Name", self.id, self.rename_file)
            self._text("Description", None, "description", "optional")
        parts = [str(p) for p in found.get("parts") or []]
        files = [p.id for p in self.sequence.project.parts if p.id]
        picker(
            "For parts",
            parts,
            files,
            lambda names: self.apply(lambda e: e.listed(None, "parts", names)),
            none="any",
            unknown=[p for p in parts if p not in files],
        )
        why("For every step, unless the step sets its own:")
        self._settings_of(None)
        with el("div", "tk-row2"):
            self._choice("Retry", None, "retry")
        self._timeout(None)
        roles = [str(r) for r in found.get("roles") or []]
        picker(
            "Instrument roles",
            roles,
            self.sequence.project.roles,
            lambda names: self.apply(lambda e: e.listed(None, "roles", names)),
            none="none",
        )
        reserved = [str(r) for r in found.get("reserve") or []]
        if roles or reserved:
            picker(
                "Reserved for the whole sequence",
                reserved,
                roles,
                lambda names: self.apply(lambda e: e.listed(None, "reserve", names)),
                none="none",
            )
        self._also(None)

    def _also(self, name: str | None) -> None:
        if self.layer:
            self.also_of_profile(name or "")
            return
        lines = self.sequence.also(name)
        if lines:
            ui.label("Also in the file").classes("tk-h3")
            for line in lines:
                why(line).classes("tk-mono")


def _shape(row: data.Row) -> tuple[Any, ...]:
    """What of a row decides which elements it is drawn with; the rest is kept current."""
    cells = tuple((m.name, m.typed, m.worded) for m in row.measures)
    return row.name, row.section, row.kind, row.skipped, row.no_limits, cells


def open_new_sequence() -> None:
    """A new, unsaved sequence, opened in the editor."""
    root = served_project_root()
    page = SequenceEditorPage("", root, "", "")
    page.ws = session.workspace(root)
    page.new_file()


def open_new_profile(sequence_id: str) -> None:
    """A new, unsaved profile of the sequence, opened on its tab of the sequence's page."""
    root = served_project_root()
    page = SequenceEditorPage(sequence_id, root, "", "")
    name = profile_edit.new_profile(session.workspace(root), sequence_id)
    session.mark_unsaved(True)
    ui.navigate.to(f"{page.url(sequence_id)}?profile={name}&select=settings&new=1")


@ui.page("/sequences/{sequence_id}/edit")
async def sequence_editor_page(
    sequence_id: str, tab: str = "", select: str = "", new: str = "", profile: str = ""
):
    page = SequenceEditorPage(sequence_id, served_project_root(), tab, select, profile)
    await open_page(page, created=bool(new))
