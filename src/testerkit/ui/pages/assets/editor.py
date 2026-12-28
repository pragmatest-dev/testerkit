"""The asset editor: every physical item and when its calibration ends.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. What all editors share is :class:`~testerkit.ui.editor.page.EditorPage`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from nicegui import ui

from testerkit import store
from testerkit.api.runner import served_project_root
from testerkit.editing import EditorProblem
from testerkit.ui import editor
from testerkit.ui.editor.elements import el, hit, set_choice, used_by, why
from testerkit.ui.editor.icons import icon_svg
from testerkit.ui.editor.marks import calibration_timeline, timeline_axis
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.project import file_content
from testerkit.ui.pages.assets import editor_data as data
from testerkit.ui.shared.components import config_error_card

_TABS = {
    "all": "All",
    "due": "Due or overdue",
    "instrument": "Instruments",
    "fixture": "Fixtures",
    "station": "Stations",
}
_MONTHS = (6, 12, 24)


class AssetEditorPage(EditorPage):
    kind = "asset"
    folder = "assets"
    route = "/assets"
    title = "Assets"
    hint = "Soonest to run out is on top."
    phone_hint = "Tap a row to change it."
    new_stem = "new_item"
    new_note = "New item. Pick what it is and give its serial number"
    one_file = False

    def __init__(self, root: Path, tab: str, select: str) -> None:
        super().__init__("", root, tab if tab in _TABS else "all", select)
        self.asked = select
        self.new_content: dict[str, Any] = {"instrument": ""}
        self.project: data.Project
        self.found: dict[str, dict[str, Any]] = {}
        self.listed: list[data.AssetRow] = []
        self.unreadable: list[str] = []
        self.today: date = datetime.now(UTC).date()

    # -- what every editor states ----------------------------------------------

    def disk_ids(self) -> set[str]:
        files = store.definition_files(self.root / "assets", project_root=self.root)
        return {path.stem for path in files}

    def broken(self) -> list[Any]:
        return []

    def read(self) -> None:
        directory = self.root / "assets"
        paths = set(store.definition_files(directory, project_root=self.root))
        paths |= {f.path for f in self.ws.changed() if f.kind == "asset"}
        contents = {path: file_content(self.ws, path) for path in paths}
        self.found = {p.stem: c for p, c in contents.items() if c is not None}
        deleted = {f.path for f in self.ws.changed() if f.change == "deleted"}
        self.unreadable = sorted(
            p.stem for p, c in contents.items() if c is None and p not in deleted
        )
        self.project = data.Project(self.ws)
        rows = [self.project.row(id, content) for id, content in self.found.items()]
        self.listed = sorted(rows, key=lambda r: (r.due or date.max, r.id))
        first = next(iter(self.project.definitions["instrument"]), "")
        self.new_content = {"instrument": first}
        if self.selected not in self.found:
            self.selected = self.first(self.tab)

    def shown(self, tab: str) -> list[data.AssetRow]:
        return [row for row in self.listed if row.on(tab, self.today)]

    def tabs(self) -> list[editor.Tab]:
        return [
            editor.Tab(key=key, label=label, count=len(self.shown(key)))
            for key, label in _TABS.items()
        ]

    def description(self) -> str:
        return "One file per physical item"

    def first(self, tab: str) -> str:
        return next((row.id for row in self.shown(tab)), "")

    def list_key(self) -> Any:
        return (self.tab, tuple(self.shown(self.tab)), tuple(self.unreadable))

    def editor(self) -> data.Editor:
        return data.Editor(self.ws, self.selected)

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        key = Path(problem.file).stem
        listed = any(row.id == key for row in self.shown(self.tab))
        return (self.tab if listed else "all"), key, key

    def ready(self) -> None:
        if self.asked in self.found:
            self.frame.panel.open()

    def new_file(self) -> None:
        if self.opened:
            self.tab = "all"  # where a new item is listed
        super().new_file()

    # -- the list --------------------------------------------------------------

    def draw_list(self) -> None:
        if self.unreadable:
            scan = store.scan_assets(project_root=self.root, skip_broken_definitions=True)
            config_error_card(self.shortened([p for p in scan.problems if p.id in self.unreadable]))
        rows = self.shown(self.tab)
        with el("div", "tk-kt tk-assets"):
            if rows:
                with el("div", "tk-kh"):
                    el("span", "", "Serial number")
                    el("span", "tk-what", "What")
                    el("span", "tk-where", "Where")
                    with el("span", "tk-tl"):
                        timeline_axis(self.today)
                    el("span", "", "Calibration")
                for row in rows:
                    self._row(row)
        if not rows:
            self._empty()
        self.add_line("+ Add a physical item", self.new_file)

    def _row(self, row: data.AssetRow) -> None:
        tone, words = data.calibration(row.due, self.today)
        with self.row(row.id):
            with hit("tk-nm", lambda: self.pick(row.id)):
                ui.html(icon_svg(row.kind, 14), sanitize=False, tag="span")
                with el("b"):
                    ui.label(row.serial or "needs a serial")
            el("span", "tk-what tk-mute", row.what)
            el("span", "tk-where tk-mute", row.where)
            with el("span", "tk-tl"):
                calibration_timeline(row.last, row.due, today=self.today, tone=tone)
            el("span", f"tk-when tk-{tone or 'mute'}", words)

    def _empty(self) -> None:
        if not self.listed:
            said = (
                "There are no assets yet. An asset is one physical item: its serial number "
                "and, for an instrument or a fixture, its calibration."
            )
        elif self.tab == "due":
            said = "Nothing here. No calibration ends in the next 30 days."
        else:
            said = (
                f"Nothing here. No asset is {'an' if self.tab == 'instrument' else 'a'} {self.tab}."
            )
        with el("div", "tk-empty"):
            ui.label(said)

    # -- the panel -------------------------------------------------------------

    def content(self) -> dict[str, Any]:
        return self.found.get(self.selected, {})

    def panel_key(self, key: str) -> Any:
        if not key:
            return None
        kind = data.kind_of(self.found[key])
        return (
            kind,
            tuple(self.project.definitions[kind].items()),
            tuple(self.project.used_by(self.found[key])),
            "" if kind == "instrument" else data.host_words(self.found[key]),
        )

    def draw_panel(self, key: str) -> None:
        if not key:
            bodies = self.frame.panel.show(
                "Nothing picked", [editor.PanelTab(key="it", label="Item")], icon="asset"
            )
            with bodies["it"]:
                why("Pick a row, or add a physical item.")
            return
        kind = data.kind_of(self.found[key])
        tabs = [("it", "Item"), ("cal", "Calibration"), ("used", "Used by")]
        if kind == "station":
            del tabs[1]
        bodies = self.show(key, tabs, "asset", self.rename_file)
        if self.ws.is_new("asset", key):
            self.drop_button(self._delete)
        else:
            self.delete_button("Delete", self._delete)
        with bodies["it"]:
            self._item(kind)
        if kind != "station":
            with bodies["cal"]:
                self._calibration(kind)
        with bodies["used"]:
            if kind == "instrument":
                used_by(
                    self.project.used_by(self.found[key]),
                    "No station names this serial number. Set it in the station, under the "
                    "instrument.",
                )
            else:
                why(data.host_words(self.found[key]))
        self.yaml_view(bodies["yaml"])

    def _set(self, key: str, value: str | date | None) -> None:
        users = self.project.used_by(self.content())
        self.apply(lambda ed: ed.value(key, value, users))

    def _text(self, label: str, key: str, *, needed: bool = False) -> None:
        field = editor.text_field(label, "", lambda t: self._set(key, t.strip()), needed=needed)

        def sync() -> None:
            value = str(self.content().get(key) or "")
            field.set_value(value)
            field.set_needed(needed and not value)

        self.on_panel(sync)

    def _date(self, label: str, key: str) -> None:
        def typed(text: str) -> None:
            day = data.as_date(text)
            if text and day is None:  # a year of more than four figures, say
                self.apply(lambda ed: ed.refuse(f"“{text}” is not a date."))
                return
            self._set(key, day)

        field = editor.text_field(label, "", typed)
        field.element.props["type"] = "date"
        field.element.props["stack-label"] = True

        def sync() -> None:
            value = self.content().get(key)
            day = data.as_date(value)
            field.set_value(day.isoformat() if day else str(value or ""))

        self.on_panel(sync)

    def _item(self, kind: str) -> None:
        editor.segmented("It is a", kind, data.KINDS, self._to_kind)
        options = self.project.definitions[kind]
        with el("div", "tk-row2"):
            picker = editor.choice(
                data.KINDS[kind],
                str(self.content().get(kind) or ""),
                {"": "needed", **{i: i for i in options}},
                lambda v: (
                    self._set(kind, v) if v != str(self.content().get(kind) or "") else None
                ),
            )
            self._text("Serial number", "serial_number", needed=True)
        with el("div", "tk-row2"):
            self._text("Where it is", "location")
            if kind == "station":
                self._text("Computer name", "hostname")
            elif kind == "fixture":
                self._text("Unit address", "uut_resource_name")

        def sync() -> None:
            value = str(self.content().get(kind) or "")
            set_choice(picker, value)
            picker.classes(remove="tk-need") if value else picker.classes(add="tk-need")

        self.on_panel(sync)

    def _to_kind(self, kind: str) -> None:
        first = next(iter(self.project.definitions[kind]), "")
        self.apply(lambda ed: ed.change_kind(kind, first))

    def _calibration(self, kind: str) -> None:
        with el("div", "tk-row2"):
            self._date("Last done", "cal_last")
            self._date("Due", "cal_due")
        with el("div", "tk-after") as after:
            el("span", "tk-mute", "Due after")
            for months in _MONTHS:
                editor.button(
                    f"{months} months",
                    lambda m=months: self.apply(lambda ed: ed.due_after(m)),
                    small=True,
                )
        with el("div", "tk-row2"):
            self._text("Lab", "cal_lab")
            self._text("Certificate", "cal_certificate")
        said = ui.label()

        def sync() -> None:
            after.set_visibility(data.as_date(self.content().get("cal_last")) is not None)
            due = data.as_date(self.content().get("cal_due"))
            tone, words = data.calibration(due, self.today)
            stops = kind == "instrument" and self.project.stops_production
            stops = stops and (due is None or tone == "fail")
            if stops:
                until = "it has a due date" if due is None else "it is renewed"
                tone, words = (
                    "fail",
                    f"{words[:1].upper()}{words[1:]}. Production runs stop until {until}.",
                )
            said.text = words if due or stops else ""
            said.classes(replace=f"tk-{tone or 'mute'}")

        self.on_panel(sync)

    def _delete(self) -> None:
        users = self.project.used_by(self.content())
        self.apply(lambda ed: ed.delete(users))
        self.new_item()
        self.frame.panel.close()


@ui.page("/assets/edit")
async def assets_editor_page(tab: str = "", select: str = ""):
    await open_page(AssetEditorPage(served_project_root(), tab, select))
