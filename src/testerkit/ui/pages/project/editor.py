"""The project settings editor: testerkit.yaml.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. What all editors share is :class:`~testerkit.ui.editor.page.EditorPage`. No
password that the file holds in an address is sent to the browser.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import ui

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import EditorProblem
from testerkit.models.config_problem import ConfigProblem
from testerkit.models.names_and_units import get_names_and_units
from testerkit.models.project import DEVELOPMENT, PhasePolicy, PolicyName
from testerkit.ui import editor
from testerkit.ui.editor.changes import repairable
from testerkit.ui.editor.dialogs import yaml_html
from testerkit.ui.editor.elements import el, hit, set_choice, why
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.session import mark_unsaved
from testerkit.ui.editor.values import UNITS, as_map, some, unit_text
from testerkit.ui.pages.project import editor_data as data
from testerkit.ui.pages.sequences import question
from testerkit.ui.pages.versions_urls import versions_url
from testerkit.ui.shared.components import config_error_card

_TABS = {"general": "General", "phases": "Phases", "prompts": "Prompts", "names": "Names"}
_DEFAULTS = {
    "default_station": "Station",
    "default_fixture": "Fixture",
    "default_sequence": "Sequence",
    "default_profile": "Profile",
}
_RARE = {
    ("session", "idle_lease_seconds"): "Give up a lost session after, s",
    ("channels", "display_max_points"): "Points drawn per chart",
    ("multi_site", "child_grace_seconds"): "Wait for a stopped site, s",
}
_ENVIRONMENT: dict[tuple[str, ...], str] = {
    ("server", "url"): "TESTERKIT_SERVER_URL",
    ("files", "backend"): "TESTERKIT_FILES_BACKEND",
}


class ProjectEditorPage(EditorPage):
    kind = "project"
    folder = "project"
    route = "/project"
    title = "Project settings"
    hint = "These settings are saved in testerkit.yaml."
    phone_hint = "Saved in testerkit.yaml."
    new_stem = data.ID
    new_note = "New testerkit.yaml. Nothing is written until you save"
    one_file = False
    checks_on_open = True
    wide = True

    def __init__(self, root: Path, tab: str, select: str) -> None:
        super().__init__(data.ID, root, tab if tab in _TABS else "general", select)
        self.found: data.Project
        self.asked = select
        self.can_new = not (root / "testerkit.yaml").is_file()

    def build(self, files: list[str]) -> None:
        super().build(files)
        self.frame.element.props["data-wide"] = "1"

    def yaml_view(self, body: ui.element, lines: Any = None) -> None:
        with body:
            view = ui.html("", sanitize=False).classes("tk-diff tk-yaml")

        def sync() -> None:
            view.content = yaml_html(self.found.shown_text())

        self.on_panel(sync)

    # -- what every editor states ----------------------------------------------

    def disk_ids(self) -> set[str]:
        return {data.ID} if (self.root / "testerkit.yaml").is_file() else set()

    def broken(self) -> list[Any]:
        try:
            store.load_project_file(self.root)
        except ConfigError as exc:
            return [ConfigProblem.from_error(exc, self.root / "testerkit.yaml")]
        return []

    def start(self, *, created: bool) -> None:
        unsaved = any(f.kind == "project" for f in self.ws.changed())
        broken = self.broken()
        if broken and not unsaved and not repairable(self.ws, "project", data.ID):
            self.found = data.Project(self.ws)
            with self.frame.list:
                self._does_not_load(broken)
            return
        super().start(created=created)

    def ready(self) -> None:
        if self.selected != "settings":
            self.frame.panel.open()

    def _does_not_load(self, broken: list[Any]) -> None:
        with el("div", "tk-empty"):
            with el("h3"):
                ui.label("testerkit.yaml does not load")
            config_error_card(self.shortened(broken))
            ui.label("Correct the file in a text editor, then reload this page.")

    def read(self) -> None:
        self.found = data.Project(self.ws)
        if self.selection() != self.selected:
            self.selected = "settings"

    def tabs(self) -> list[editor.Tab]:
        if not self.found.exists:
            return []
        counts = {
            "prompts": len(self.found.entries("required_inputs")),
            "names": len(self.found.entries("condition_names")) + len(self.found.entries("units")),
        }
        found = [editor.Tab(key=k, label=v, count=counts.get(k)) for k, v in _TABS.items()]
        return [*found, editor.Tab(key="versions", label="Versions", action=True, end=True)]

    def _tab(self, key: str) -> None:
        if key == "versions":
            ui.navigate.to(versions_url("project", ""))
            return
        super()._tab(key)

    def description(self) -> str:
        return "testerkit.yaml"

    def first(self, tab: str) -> str:
        return "settings"

    def selection(self) -> str:
        tag, _, name = self.selected.partition("|")
        if self.tab == "phases" and tag == "ph" and name in self.found.phases:
            return self.selected
        if self.tab == "prompts" and tag == "pr" and name in self.found.prompts():
            return self.selected
        return "settings"

    def list_key(self) -> Any:
        found = self.found
        if not found.exists:
            return ("none", self.disk_ids() == set())
        if self.tab == "general":
            chosen = [found.value((key,)) for key in _DEFAULTS]
            return (self.tab, tuple(chosen), tuple(tuple(found.options(k)) for k in _DEFAULTS))
        if self.tab == "phases":
            return (self.tab, tuple(found.phases))
        if self.tab == "prompts":
            return (self.tab, tuple(found.prompts()))
        entries = (found.entries("condition_names"), found.entries("units"))
        return (self.tab, *(tuple(map(str, e)) for e in entries))

    def editor(self) -> data.Editor:
        return data.Editor(self.ws)

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        top, _, rest = (problem.field or "").partition(".")
        name = rest.partition(".")[0]
        if top == "required_inputs":
            return "prompts", f"pr|{name}", name
        if top == "phases":
            return "phases", f"ph|{name}", name
        if top in ("condition_names", "units"):
            return "names", "settings", name
        return "general", "settings", ""

    def _go_to(self, problem: EditorProblem) -> None:
        with self.frame.element:
            if problem.file != "testerkit.yaml":
                fix = f" {problem.fix}" if problem.fix else ""
                self.frame.note.changed(f"In {problem.file}: {problem.problem}.{fix}", undo=False)
                return
            tab, key, _ = self.place(problem)
            if tab != self.tab:
                self._tab(tab)
                self.render()
            self.selected = ""
            self.pick(key)

    def render(self) -> None:
        super().render()
        self.frame.offer_new(not self.found.exists)

    def new_file(self) -> None:
        if self._saving or not hasattr(self, "ws"):
            return
        with self.frame.element:
            if data.Project(self.ws).exists or self.disk_ids():
                self.frame.note.refused("testerkit.yaml is there already.")
                return
            self.ws.new("project", data.ID, {"name": self.root.name})
            mark_unsaved(True)
            self._changed()
            self.frame.note.changed(self.new_note)

    def _drop(self) -> None:
        with self.frame.element:
            self.ws.delete("project", data.ID)
            mark_unsaved(bool(self.ws.changed()))
            self._changed()
            self.frame.note.changed("Dropped the new testerkit.yaml")
            self.frame.panel.close()

    # -- the lists -------------------------------------------------------------

    def fault(self, field: str) -> str:
        """What the check says of a setting; empty when nothing."""
        for found in self.problems:
            at = found.field or ""
            # a problem of a group, such as `session`, is one of each field in it
            here = at == field or at.startswith(f"{field}.") or (at and field.startswith(f"{at}."))
            if found.file == "testerkit.yaml" and here:
                return f"{found.problem}. {found.fix or ''}".replace("`", "").strip()
        return ""

    def _fault_line(self, field: str, mark: editor.Field | None = None) -> None:
        line = ui.label("").classes("tk-why tk-warn")

        def sync() -> None:
            said = self.fault(field)
            line.text = said
            line.set_visibility(bool(said))
            if mark is not None:
                mark.set_needed(bool(said))

        self.on_list(sync)

    def draw_list(self) -> None:
        if not self.found.exists:
            self._empty()
            return
        {
            "general": self._general,
            "phases": self._phases,
            "prompts": self._prompts,
            "names": self._names,
        }[self.tab]()

    def _empty(self) -> None:
        if self.disk_ids():
            self._does_not_load(self.broken())
            return
        with el("div", "tk-empty"):
            with el("h3"):
                ui.label("There is no testerkit.yaml here")
            why(
                "Without it, runs use the usual settings. **New** starts one with the folder's "
                "name; nothing is written until you save.".replace("**", "")
            )
            editor.button("New", self.new_file, primary=True)

    def _value(self, path: tuple[str, ...], value: Any) -> None:
        self.apply(lambda e: e.value(path, value))

    def _general(self) -> None:
        with el("div", "tk-gen"):
            with el("section"):
                with el("h3"):
                    ui.label("When a run does not say")
                why("A station naming this computer wins; so do a profile's fixture and sequence.")
                for key, label in _DEFAULTS.items():
                    self._default(key, label)
                with self._line("Instruments"):
                    mock = editor.segmented(
                        "Instruments",
                        "",
                        {"real": "Real", "simulated": "Simulated"},
                        lambda v: self._value(("mock_instruments",), v == "simulated"),
                        bare=True,
                    )
                    self.on_list(
                        lambda: mock.set_value(
                            "simulated" if self.found.value(("mock_instruments",)) else "real"
                        )
                    )
            with el("section"):
                with el("h3"):
                    ui.label("Project")
                self._text("Name", ("name",), "needed")
                self._text(
                    "Results folder",
                    ("data_dir",),
                    "your user account's folder",
                    "Restart testerkit serve after a change. Saved runs stay.",
                )
                self._text(
                    "Server address",
                    ("server", "url"),
                    "none",
                    "Used by testerkit connect and forward.",
                )
                self._text(
                    "Attachments go to",
                    ("files", "backend"),
                    "the results folder",
                    "After a change, links to earlier files stop working.",
                )
            with el("section"):
                with el("h3"):
                    ui.label("Rarely needed")
                for path, label in _RARE.items():
                    self._number(label, path)
        editor.button("Show testerkit.yaml", lambda: self.frame.panel.open()).classes(
            "tk-phone tk-showyaml"
        )

    def _line(self, label: str) -> ui.element:
        line = el("div", "tk-gr")
        with line:
            el("span", "tk-grl", label)
        return line

    def _default(self, key: str, label: str) -> None:
        options = self.found.options(key)
        value = str(self.found.value((key,)) or "")
        listed = {"": "none", **{name: name for name in options}}
        if value and value not in options:
            listed[value] = f"{value} (not in the project)"
        with self._line(label):
            picker = editor.choice(
                label,
                value,
                listed,
                lambda v: (
                    self._value((key,), v) if v != str(self.found.value((key,)) or "") else None
                ),
                bare=True,
            )
            self._fault_line(key)
        self.on_list(lambda: set_choice(picker, str(self.found.value((key,)) or "")))

    def _text(self, label: str, path: tuple[str, ...], empty: str, note: str = "") -> None:
        with self._line(label):
            field = editor.text_field(
                label, "", lambda t: self._value(path, t), placeholder=empty, bare=True
            )
            if path in data.ADDRESSES:
                field.element.props["data-address"] = "1"
            if note:
                why(note)
            if path in data.ADDRESSES:
                held = why(f"Has a password. {_ENVIRONMENT[path]} can hold it instead.")
                self.on_list(lambda: held.set_visibility(self.found.hidden_in(path)))
            self._fault_line(".".join(path), field)
        self.on_list(lambda: field.set_value(str(self.found.value(path) or "")))

    def _number(self, label: str, path: tuple[str, ...]) -> None:
        with self._line(label):
            field = editor.number_field(
                label,
                None,
                lambda v: self._value(path, v),
                lambda reason: self.frame.note.refused(reason),
                placeholder=data.usual(path),
                bare=True,
            )
            self._fault_line(".".join(path), field)

        def sync() -> None:
            value = self.found.value(path)
            field.set_value(value if isinstance(value, int | float) else str(value or ""))

        self.on_list(sync)

    # -- phases ----------------------------------------------------------------

    def _phases(self) -> None:
        phases = self.found.phases
        with el("div", "tk-phases"):
            with el("table"):
                with el("tr"):
                    el("th", "", "A run must meet")
                    for phase in phases:
                        with el("th") as head:
                            with hit("tk-phn", lambda p=phase: self.pick(f"ph|{p}")) as name:
                                ui.label(self.found.hide(phase))
                            name.props["title"] = self.found.hide(phase)
                        self.rows[f"ph|{phase}"] = head
                    with el("th"):
                        editor.button("+ Phase", self._add_phase, small=True)
                for name, words in data.requirements():
                    with el("tr"):
                        el("th", "", words)
                        for phase in phases:
                            with el("td"):
                                self._tick(phase, name, words)
                        el("td")
        with el("div", "tk-reqkey tk-mute"):
            with el("span"):
                el("i", "tk-req tk-y", "✓")
                ui.label("on, the usual").classes("inline")
            with el("span"):
                el("i", "tk-req tk-y tk-set", "✓")
                el("i", "tk-req tk-set")
                ui.label("set in this file").classes("inline")

    def _tick(self, phase: str, name: PolicyName, words: str) -> None:
        with hit("tk-req", lambda: self.apply(lambda e: e.tick(phase, name))) as box:
            mark = ui.label("")
        box.props["aria-label"] = f"{self.found.hide(phase)}: {words}"

        def sync() -> None:
            if phase not in self.found.phases:
                return
            on = self.found.holds(phase, name)
            mark.text = "✓" if on else ""
            box.classes(add="tk-y") if on else box.classes(remove="tk-y")
            stated = self.found.written(phase, name) is not None
            box.classes(add="tk-set") if stated else box.classes(remove="tk-set")
            box.props["aria-pressed"] = "true" if on else "false"
            box.update()

        self.on_list(sync)

    def _add_phase(self) -> None:
        name = self.apply(lambda e: e.add_phase())
        if name:
            self.pick(f"ph|{name}")

    def _delete_phase(self, name: str) -> None:
        self.apply(lambda e: e.delete_phase(name))

    def _rename_phase(self, old: str, text: str) -> None:
        if self.apply(lambda e: e.rename_phase(old, text), lambda new: f"ph|{new}") is None:
            self.redraw_panel()

    # -- prompts ---------------------------------------------------------------

    def _prompts(self) -> None:
        prompts = self.found.prompts()
        if prompts:
            with el("div", "tk-kt tk-prompts"):
                with el("div", "tk-kh"):
                    el("span", "", "Name")
                    el("span", "", "Text shown")
                    el("span", "", "Answer")
                for name in prompts:
                    self._prompt_row(name)
        else:
            with el("div", "tk-empty"):
                why(
                    "Nothing is asked when a run starts. Add a prompt for what every run needs, "
                    "such as an order number."
                )
        self.add_line("+ Add a prompt", self._add_prompt)

    def _prompt_row(self, name: str) -> None:
        key, shown = f"pr|{name}", self.found.hide(name)
        with self.row(key):
            with hit("tk-nm", lambda: self.pick(key)):
                with el("b"):
                    ui.label(shown)
            message = editor.text_field(
                f"Text shown for {shown}",
                "",
                lambda t: self._ask(name, lambda e: e.prompt_text(name, t)),
                cell=True,
                needed=True,
            )
            self.cell(key, message)
            kind = el("span", "tk-mute tk-one")
            with kind:
                said = ui.label("")

        def sync() -> None:
            asked = self.found.prompts().get(name)
            if asked is None:
                return
            message.set_value(asked.message)
            message.set_needed(not asked.message.strip())
            if asked.kind == "choice":
                said.text = " / ".join(asked.choices) or "needs choices"
            else:
                said.text = question.KINDS.get(asked.kind, asked.kind)

        self.on_list(sync)

    def _ask(self, name: str, change: Callable[[data.Editor], Any]) -> None:
        self.apply(change)

    def _add_prompt(self) -> None:
        name = self.apply(lambda e: e.add_prompt())
        if name:
            self.pick(f"pr|{name}")

    def _delete_prompt(self, name: str) -> None:
        self.apply(lambda e: e.delete_prompt(name))

    def _rename_prompt(self, old: str, text: str) -> None:
        if self.apply(lambda e: e.rename_prompt(old, text), lambda new: f"pr|{new}") is None:
            self.redraw_panel()

    # -- names and units -------------------------------------------------------

    def _names(self) -> None:
        with el("div", "tk-ksec"):
            with el("h3"):
                ui.label("Conditions")
            el("span", "tk-mute", "names that tests sweep or a part uses")
        with el("div", "tk-kt tk-names"):
            for name in self.found.entries("condition_names"):
                self._name_row("condition_names", str(name))
        self.add_line("+ Add a condition name", lambda: self._add_entry("condition_names"))
        with el("div", "tk-ksec"):
            with el("h3"):
                ui.label("Your own units")
            el("span", "tk-mute", "besides the ones TesterKit knows")
        with el("div", "tk-kt tk-names"):
            for name in self.found.entries("units"):
                self._name_row("units", str(name))
        self.add_line("+ Add a unit", lambda: self._add_entry("units"))

    def _name_row(self, mapping: str, name: str) -> None:
        def rename(text: str) -> bool:
            return self.apply(lambda e: e.rename_entry(mapping, name, text)) is not None

        def held() -> dict[str, Any]:
            shown = as_map(self.found.shown.get(mapping))
            return as_map(shown.get(name))

        shown = self.found.hide(name)
        with el("div", "tk-kr tk-flat"):
            editor.text_field(f"Name of {shown}", shown, rename, cell=True)
            if mapping == "condition_names":
                field = editor.text_field(
                    f"Description of {shown}",
                    "",
                    lambda t: self.apply(lambda e: e.entry_value(mapping, name, "description", t)),
                    placeholder="description",
                    cell=True,
                )
                self.on_list(
                    lambda: field.set_value(self.found.hide(str(held().get("description") or "")))
                )
            else:
                quantities = get_names_and_units().quantities
                picker = editor.choice(
                    f"Quantity of {shown}",
                    str(held().get("quantity") or ""),
                    {q: q.replace("_", " ") for q in quantities},
                    lambda q: (
                        self.apply(lambda e: e.entry_value(mapping, name, "quantity", q))
                        if q != str(held().get("quantity") or "")
                        else None
                    ),
                    cell=True,
                )
                self.on_list(lambda: set_choice(picker, str(held().get("quantity") or "")))
            editor.button(
                icon="x",
                label=f"Remove {shown}",
                on_click=lambda: self.apply(lambda e: e.delete_entry(mapping, name)),
                ghost=True,
                small=True,
            )

    def _add_entry(self, mapping: str) -> None:
        self.apply(lambda e: e.add_entry(mapping))

    # -- the panel -------------------------------------------------------------

    _on_file = False
    """Whether the panel shows the whole file, with nothing picked."""

    def panel_key(self, key: str) -> Any:
        new = self.found.exists and self.ws.is_new("project", data.ID)
        if key.startswith("pr|"):
            asked = self.found.prompts()[key[3:]]
            return (new, asked.kind)
        return new

    def draw_panel(self, key: str) -> None:
        tag, _, name = key.partition("|")
        if self._on_file and tag:
            self.frame.panel.active = ""  # the file's YAML was up only for want of a pick
        self._on_file = tag not in ("ph", "pr")
        if tag == "ph":
            self._phase_panel(name)
        elif tag == "pr":
            self._prompt_panel(name)
        else:
            bodies = self.show("testerkit.yaml", [], "settings", None)
            self.yaml_view(bodies["yaml"])
            if self.found.exists and self.ws.is_new("project", data.ID):
                self.drop_button(self._drop)

    def _phase_panel(self, name: str) -> None:
        rename = None if name == DEVELOPMENT else lambda t: self._rename_phase(name, t)
        shown = self.found.hide(name)
        bodies = self.show(shown, [("what", "What it means")], "settings", rename)
        if name != DEVELOPMENT:
            self.delete_button("Delete", lambda: self._delete_phase(name))
        with bodies["what"]:
            box = el("div")

        def sync() -> None:
            if name not in self.found.phases:
                return
            held = [r for r, _ in data.requirements() if self.found.holds(name, r)]
            users = self.found.users(name)
            box.clear()
            with box:
                if held:
                    ui.label(f"In {shown}:")
                    with el("ul", "tk-ul"):
                        for requirement in held:
                            described = PhasePolicy.model_fields[requirement].description or ""
                            described = described.replace("required_inputs", "required inputs")
                            with el("li"):
                                ui.label(described.replace("`", ""))
                else:
                    ui.label(f"In {shown}: nothing is required. Good for trying things.")
                if users:
                    why(f"Named by {some(users)}.")

        self.on_panel(sync)
        self.yaml_view(bodies["yaml"])

    def _prompt_panel(self, name: str) -> None:
        asked = self.found.prompts()[name]
        bodies = self.show(
            self.found.hide(name),
            [("set", "Prompt")],
            "prompt",
            lambda t: self._rename_prompt(name, t),
        )
        self.delete_button("Delete", lambda: self._delete_prompt(name))
        with bodies["set"]:
            text = editor.text_field(
                "Text shown",
                asked.message,
                lambda t: self._ask(name, lambda e: e.prompt_text(name, t)),
                placeholder="What should the operator enter?",
                lines="\n" in asked.message,
            )
            editor.segmented(
                "Answer",
                asked.kind,
                question.KINDS,
                lambda k: self._ask(name, lambda e: e.prompt_kind(name, k)),
            )
            choices = unit = None
            if asked.kind == "choice":
                choices = editor.text_field(
                    "Choices, with commas",
                    asked.choices_text,
                    lambda t: self._ask(name, lambda e: e.prompt_choices(name, t)),
                    placeholder="day, night",
                )
            if asked.kind == "number":
                units = [*UNITS, *map(str, self.found.entries("units"))]
                unit = editor.choice(
                    "Unit",
                    asked.unit,
                    {"": "none", **{u: self.found.hide(unit_text(u)) for u in units}},
                    lambda u: (
                        self._ask(name, lambda e: e.prompt_unit(name, u))
                        if u != self.found.prompts()[name].unit
                        else None
                    ),
                )
            why("Asked once when a run starts, and saved with its results.")
            fault = ui.label("").classes("tk-why tk-warn")

        def sync() -> None:
            now = self.found.prompts().get(name)
            if now is None:
                return
            text.set_value(now.message)
            text.set_needed(not now.message.strip())
            if choices is not None:
                choices.set_value(now.choices_text)
                choices.set_needed(not now.choices)
            if unit is not None:
                set_choice(unit, now.unit)
            said = self.fault(f"required_inputs.{name}")
            fault.text = said
            fault.set_visibility(bool(said))

        self.on_panel(sync)
        self.yaml_view(bodies["yaml"])


@ui.page("/project/edit")
async def project_editor_page(tab: str = "", select: str = ""):
    await open_page(ProjectEditorPage(Path.cwd(), tab, select))
