"""The sequence editor: a sequence's steps on one line each, and what one of them is set to.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. What all editors share is :class:`~testerkit.ui.editor.page.EditorPage`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nicegui import ui

from testerkit.editing import CheckResult, EditorProblem
from testerkit.execution.sequence import StepVectors, StepWarning
from testerkit.store import definition_path, scan_sequences
from testerkit.ui.editor.controls import choice, number_field, picker, text_field
from testerkit.ui.editor.elements import el, fold_line, hit, why
from testerkit.ui.editor.icons import icon_svg
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.values import count_text
from testerkit.ui.pages.sequences import editor_data as data


class SequenceEditorPage(EditorPage):
    kind = "sequence"
    folder = "sequences"
    route = "/sequences"
    title = "Sequences"
    hint = "Pick a row to set it up."
    phone_hint = "Tap a row to set it up."
    new_stem = "new_sequence"
    new_content: dict[str, Any] = {}
    new_note = "New sequence. Name the file"
    can_new = False  # steps cannot be added here yet, so a new file would stay empty
    checks_on_open = True  # the vector counts and the notes come from the check

    def __init__(self, sequence_id: str, root: Path, tab: str, select: str) -> None:
        super().__init__(sequence_id, root, "steps", select)
        self.sequence: data.Sequence
        self.folded: set[str] = set()
        self.counts: dict[str, StepVectors] = {}
        self.broken_now = False
        self.warnings: dict[str, list[str]] = {}
        self.left: dict[str, list[str]] = {}

    # -- what every editor states ----------------------------------------------

    def disk_ids(self) -> set[str]:
        scan = scan_sequences(project_root=self.root)
        return {s.id for s in scan.items if s.id} | {p.id for p in scan.problems if p.id}

    def broken(self) -> list[Any]:
        return [p for p in scan_sequences(project_root=self.root).problems if p.id == self.id]

    def read(self) -> None:
        self.sequence = data.Sequence(self.ws, self.id, data.Project(self.ws))

    def ask(self) -> CheckResult:
        return self.ws.check()

    def take(self, answer: CheckResult) -> list[EditorProblem]:
        path, _ = definition_path("sequence", self.id, self.root)
        file = str(path.resolve().relative_to(self.root.resolve()))
        self.counts = {count.step: count for count in answer.vectors.get(file, [])}
        here = [p for p in answer.problems if p.file == file]
        self.broken_now = bool(here)
        self.left, self.warnings = {}, {}
        for problem in here:
            step = self.sequence.at(problem.field or "")
            fix = problem.fix or ""
            said = f"{problem.problem}. {fix[:1].upper()}{fix[1:]}".strip()
            self.left.setdefault(step, []).append(said)
        found: dict[str, list[StepWarning]] = {}
        for warning in answer.warnings.get(file, []):
            found.setdefault(warning.step.partition("/")[0], []).append(warning)
        self.warnings = {step: data.short_warnings(step, w) for step, w in found.items()}
        return answer.problems

    def description(self) -> str:
        return str(self.sequence.all.get("description") or "")

    def first(self, tab: str) -> str:
        return next((f"s|{name}" for name in self.sequence.rows), "settings")

    def list_key(self) -> Any:
        rows = tuple(row.model_dump_json() for row in self.sequence.rows.values())
        return rows, tuple(sorted(self.folded)), self._whole()

    def editor(self) -> data.Editor:
        return data.Editor(self.sequence)

    def named_by(self, id: str) -> list[str]:
        return self.sequence.project.named_by(id)

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        name = self.sequence.at(problem.field or "")
        return self.tab, f"s|{name}" if name else "settings", name

    # -- the list --------------------------------------------------------------

    def draw_list(self) -> None:
        if not self.sequence.rows:
            with el("div", "tk-empty"):
                with el("h3"):
                    ui.label("This sequence has no steps.")
                ui.label(f"Add them in sequences/{self.id}.yaml, then reload this page.")
        with el("div", "tk-kt tk-steps"):
            with el("div", "tk-kh"):
                for text, classes in (
                    ("Step", ""),
                    ("Measures", ""),
                    ("Low", "tk-r"),
                    ("High", "tk-r"),
                    ("Unit", ""),
                    ("With", ""),
                ):
                    el("span", classes, text)
            self._whole_row()
            for section in self.sequence.sections:
                folded = section.key in self.folded
                note = str(len(section.names))
                if folded:
                    note = ", ".join(section.names)
                elif section.key == "cleanup":
                    note += ", always runs"
                fold_line(section.title, note, folded, lambda k=section.key: self._fold(k))
                if not folded:
                    for name in section.names:
                        self._step_row(self.sequence.rows[name])

    def _fold(self, key: str) -> None:
        self.folded ^= {key}
        self.render_list()

    def _whole(self) -> tuple[str, ...]:
        """The chips of the row of the whole sequence."""
        found = self.sequence.all
        chips = []
        if found.get("params"):
            chips.append(count_text(len(found["params"]), "param"))
        swept = [n for layer in found.get("sweeps") or [] for n in layer]
        if swept:
            chips.append(f"repeats over {', '.join(swept)}")
        return tuple(chips)

    def _name(self, key: str, icon: str, text: str) -> None:
        with hit("tk-nm", lambda: self.pick(key)):
            ui.html(icon_svg(icon, 15), sanitize=False, tag="span")
            el("b", "tk-one", text)

    def _whole_row(self) -> None:
        with self.row("settings", "tk-whole"):
            self._name("settings", "sequence", "Whole sequence")
            el("span", "tk-hp tk-col tk-span")
            self._marks("", self._whole(), ", ".join(self._whole()) or "settings")

    def _step_row(self, row: data.Row) -> None:
        key = f"s|{row.name}"
        classes = ["tk-skipped" if row.skipped else "", "tk-many" if len(row.measures) > 1 else ""]
        with self.row(key, " ".join(classes)) as line:
            self._name(key, row.kind, row.name)
            first, *others = row.measures or [None]
            if row.no_limits:
                el("span", "tk-hp tk-col tk-nothing", row.no_limits)
            else:
                self._limit_cells(first)
            self._marks(row.name, tuple(row.chips), data.summary(row), line)
            for measure in others:  # a line each, under the step's name and beside its chips
                el("span", "tk-hp")
                self._limit_cells(measure)
                el("span", "tk-hp tk-col")

    def _limit_cells(self, m: data.Measure | None) -> None:
        """The cells of one measurement: its name, low, high and unit."""
        if m is None:  # a test that records nothing the files show
            el("span", "tk-hp tk-col")
            el("span", "tk-hp tk-col tk-span")
            return
        el("span", "tk-hp tk-col tk-one tk-mute", m.name).props["title"] = m.name
        style = f"tk-from-{m.source}" if m.source else ""
        if m.text:
            cell = el("span", f"tk-hp tk-col tk-span tk-one {style}", m.text)
            cell.props["title"] = m.line
            return
        for text, classes in (
            (m.side(m.low), f"tk-r {style if m.low else 'tk-mute'}"),
            (m.side(m.high), f"tk-r {style if m.high else 'tk-mute'}"),
            (m.unit, f"tk-un {style}"),
        ):
            cell = el("span", f"tk-hp tk-col tk-one {classes}", text)
            cell.props["title"] = m.line

    def _marks(
        self, name: str, chips: tuple[str, ...], summary: str, line: ui.element | None = None
    ) -> None:
        """The last column of a row, which also says what the check found; on a narrow screen
        a few words in its place."""
        wide = el("span", "tk-hp tk-col tk-with")
        narrow = el("span", "tk-ph")

        def sync() -> None:
            found = self._found(name)
            if line is not None:
                todo = bool(self.left.get(name))
                line.classes(add="tk-todo") if todo else line.classes(remove="tk-todo")
            wide.clear()
            with wide:
                for text, tone, title in [*found, *((c, "", c) for c in chips)]:
                    el("span", f"tk-chip tk-{tone}", text).props["title"] = title
            narrow.clear()
            with narrow:
                if found:
                    text, tone, _ = found[0]
                    el("span", f"tk-chip tk-{tone}", text)
                if summary:
                    el("span", "tk-mute", summary)
                el("span", "tk-chev tk-mute", "▾")

        self.on_list(sync)

    def _found(self, name: str) -> list[tuple[str, str, str]]:
        """What the check says of a row, as chips: text, tone and the whole of it."""
        found = []
        if left := self.left.get(name):
            found.append((f"{count_text(len(left), 'thing')} left", "warn", " ".join(left)))
        row = self.sequence.rows.get(name)
        if row is not None:
            said = data.count_chip(
                self.counts.get(name),
                loops=row.loops,
                pending=self.pending,
                broken=self.broken_now,
            )
            if said:
                found.append((said[0], said[1], said[0]))
        if warnings := self.warnings.get(name):
            found.append((count_text(len(warnings), "note"), "warn", " ".join(warnings)))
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
        if name is None:
            found = sequence.all
            return (
                self.id,
                tuple(found.get("roles") or []),
                str(found.get("reserve")),
                tuple(sequence.also(None)),
                tuple(sequence.project.roles),
            )
        step = sequence.steps[name]
        return (
            sequence.rows[name].model_dump_json(),
            str(step.get("requires")),
            str(step.get("connections")),
            tuple(sequence.earlier(name)),
            tuple(sequence.also(name)),
            tuple(sequence.project.connections),
        )

    def draw_panel(self, key: str) -> None:
        name = key.partition("|")[2]
        if name:
            row = self.sequence.rows[name]
            bodies = self.show(name, [("prop", "Properties")], row.kind, None)
            with bodies["prop"]:
                self._step_panel(row)
        else:
            bodies = self.show("Whole sequence", [("prop", "Properties")], "sequence", None)
            with bodies["prop"]:
                self._sequence_panel()
        self.yaml_view(
            bodies["yaml"],
            lambda text: data.step_lines(text, name) if name else range(0),
        )

    def _notes(self, name: str) -> None:
        """What the check says of the item, above its fields."""
        box = el("div", "tk-notes")

        def sync() -> None:
            box.clear()
            with box:
                for text in [*self.left.get(name, []), *self.warnings.get(name, [])]:
                    why(text).classes("tk-warn")

        self.on_panel(sync)

    def _choice(self, label: str, name: str | None, key: str) -> None:
        def changed(value: str) -> None:
            if key == "retry":
                self.apply(lambda e: e.retry(name, value))
            else:
                self.apply(lambda e: e.set(name, key, value))

        value, offered = data.options(self.sequence, name, key)
        select = choice(label, value, offered, changed)

        def sync() -> None:
            now, options = data.options(self.sequence, name, key)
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

    def _timeout(self, name: str | None) -> None:
        def value() -> float | None:
            found = self._held(name).get("timeout_seconds")
            return found if isinstance(found, int | float) else None

        def typed(number: float | None) -> None:
            whole = int(number) if number is not None and number.is_integer() else number
            self.apply(lambda e: e.set(name, "timeout_seconds", whole))

        inherited = None if name is None else self.sequence.all.get("timeout_seconds")
        field = number_field(
            "Timeout, s per vector",
            value(),
            typed,
            self.frame.note.refused,
            placeholder=f"{inherited} (default)" if inherited else "none",
        )
        self.on_panel(lambda: field.set_value(value()))

    def _settings_of(self, name: str | None) -> None:
        with el("div", "tk-row2"):
            self._choice("On fail", name, "on_fail")
            self._choice("On error", name, "on_error")

    def _step_panel(self, row: data.Row) -> None:
        name, step = row.name, self.sequence.steps[row.name]
        self._notes(name)
        cleanup = row.section == "cleanup"
        code = row.kind in ("test", "action")
        if not cleanup:
            needs = [str(n) for n in step.get("requires") or []]
            earlier = self.sequence.earlier(name)
            if needs or earlier:
                picker(
                    "Needs",
                    needs,
                    earlier,
                    lambda names: self.apply(lambda e: e.listed(name, "requires", names)),
                    none="nothing",
                )
            self._settings_of(name)
        if code:
            with el("div", "tk-row2"):
                self._choice("Retry", name, "retry")
                self._timeout(name)
            connections = step.get("connections")
            if not isinstance(connections, dict):
                chosen = [str(c) for c in connections or []]
                known = self.sequence.project.connections
                picker(
                    "Connections",
                    chosen,
                    known,
                    lambda names: self.apply(lambda e: e.listed(name, "connections", names)),
                    none="chosen by the test",
                    unknown=[c for c in chosen if c not in known],
                )
        with el("div", "tk-row2"):
            self._text("Skip reason", name, "skip", "not skipped")
            self._text("Description", name, "description", "optional")
        if row.measures:
            ui.label("Limits").classes("tk-h3")
            for measure in row.measures:
                why(measure.line)
                for line in measure.by_part:
                    why(line).classes("tk-indent")
        self._also(name)

    def _sequence_panel(self) -> None:
        self._notes("")
        found = self.sequence.all
        with el("div", "tk-row2"):
            text_field("Name", self.id, self.rename_file)
            self._text("Description", None, "description", "optional")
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
        lines = self.sequence.also(name)
        if lines:
            ui.label("Also in the file").classes("tk-h3")
            for line in lines:
                why(line).classes("tk-mono")


@ui.page("/sequences/{sequence_id}/edit")
async def sequence_editor_page(sequence_id: str, tab: str = "", select: str = "", new: str = ""):
    page = SequenceEditorPage(sequence_id, Path.cwd(), tab, select)
    await open_page(page, created=bool(new))
