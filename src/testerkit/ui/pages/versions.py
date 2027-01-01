"""The **Versions** tab of a definition: each version git or the runs have, newest first.

One line per version; the picked one shows in the editors' side panel with its settings, its
YAML and its units. The list is read when the tab is first opened, off the event loop. Names,
values and commit messages are drawn as text elements, never as HTML.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from urllib.parse import quote

from nicegui import run, ui

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.runner import served_project_root
from testerkit.config_history import (
    Detail,
    History,
    Version,
    VersionText,
    describe_versions,
    load_history,
    of_repository,
    reusable_text,
    version_text,
)
from testerkit.config_versions import SettingChange
from testerkit.data.data_dir import resolve_data_dir
from testerkit.editing import Workspace
from testerkit.execution._git import get_git_remote, get_project_name
from testerkit.models.run_config import SectionKind
from testerkit.store import scan_profiles
from testerkit.ui.editor import session
from testerkit.ui.editor.elements import el, hit
from testerkit.ui.editor.frame import PanelTab, SidePanel
from testerkit.ui.pages.results import configuration  # noqa: F401  (adds the stylesheet)
from testerkit.ui.pages.versions_urls import editor_url
from testerkit.ui.shared.components import page_header, render_no_data_card, render_skeleton
from testerkit.ui.shared.config_parts import (
    HIDDEN_VALUE,
    PICKED_ABOVE_SHEET,
    changes_table,
    counted,
    facts,
    load_failed,
    settings_list,
    text,
    words,
)
from testerkit.ui.shared.timestamps import local_time_text

_log = logging.getLogger(__name__)

# Versions drawn at once, and units in the panel.
_PAGE = 15
_UNITS = 8
# Units drawn as ticks on a row.
_TICKS = 36


def _day(moment: object) -> str:
    return local_time_text(moment)[:10]


def _title(history: History, version: Version) -> tuple[str, str]:
    """A version's two lines: what it is, and where it came from."""
    if version.source == "commit":
        if commit := version.commit:
            return commit.message, f"{commit.commit}, {commit.author}, {_day(commit.date)}"
        return "Where this clone's history starts", "no commit or author"
    on = f"based on {version.sha[:7]}" if version.sha else ""
    if version.source == "file" and not version.runs:
        day = f"Changed {_day(version.changed_on_disk)}" if version.changed_on_disk else "Changed"
        if history.git == "found":
            return day, ", ".join(filter(None, ("not committed", on)))
        return day, "no run yet"
    if version.missing_commit:
        return "Commit not found here", f"{version.missing_commit}, run on {_day(version.first)}"
    if history.git == "found":
        return f"Not committed, {_day(version.first)}", on
    return f"First used {_day(version.first)}", f"last used {_day(version.last)}"


def _change(change: SettingChange, more: int) -> None:
    """The first change on two lines: the setting, then its old and new value. The old value
    is left out when both do not fit one line."""
    with el("span", "tk-ver-set"):
        el("span", "tk-cfg-key", change.label)
        if change.kind != "changed":
            el("span", "tk-cfg-new tk-cfg-b", change.kind)
        if more:
            el("span", "tk-cfg-more tk-mute", f"and {more} more")
    if change.kind != "changed":
        return
    # Drawn new value first and laid out in reverse, so the old one is what wraps away.
    with el("span", "tk-ver-val"):
        el("span", "tk-cfg-new tk-cfg-b", change.run or "")
        with el("span", "tk-ver-old"):
            el("span", "tk-cfg-old", change.committed or "")
            el("span", "tk-cfg-arrow", "→")


def _used(version: Version) -> tuple[str, int]:
    """How many units, or runs where a run named none, and how many of them failed."""
    if version.units_unknown:
        return counted(version.runs, "run"), version.failed_runs
    return counted(len(version.units), "unit"), version.failed


def _dot(history: History, version: Version) -> str:
    if history.git != "found":
        return "tk-ver-grey"
    return "tk-ver-black" if version.source == "commit" else "tk-ver-orange"


def _ticks(version: Version) -> str:
    """The units as ticks, oldest first, a failed one taller."""
    units = version.units[:_TICKS][::-1]
    bars = "".join(
        f'<rect x="{i * 3}" y="{2 if u.failed else 6}" width="2" height="{16 if u.failed else 8}"'
        f' class="{"tk-ver-bad" if u.failed else "tk-ver-ok" if u.outcome == "passed" else ""}"/>'
        for i, u in enumerate(units)
    )
    return f'<svg width="{_TICKS * 3}" height="20" aria-hidden="true">{bars}</svg>'


def versions_view(kind: SectionKind, name: str) -> None:
    """The list of versions, drawn into the current container and filled at once."""
    holder = ui.column().classes("testerkit-holder w-full")
    view = _View(kind, name, holder)
    ui.timer(0, view.load, once=True)


def versions_tab(tabs: ui.tabs, kind: SectionKind, name: str) -> None:
    """Fill the tab panel entered now, which is the one of the ``Versions`` tab of *tabs*,
    when that tab is first opened."""
    holder = ui.column().classes("testerkit-holder w-full")
    view = _View(kind, name, holder)

    async def opened(event) -> None:
        if event.value == "Versions":
            await view.load()

    tabs.on_value_change(opened)


def observed_or(kind: SectionKind, name: str, back: str, missing: Callable[[], None]) -> None:
    """The page of a definition without a file: its versions when runs name it, else what
    *missing* draws, or the reason when no run can be known to be this project's. The runs are
    asked off the event loop."""
    holder = ui.column().classes("testerkit-holder w-full")

    async def find() -> None:
        found = await run.io_bound(is_observed, kind, name)
        findable = found or await run.io_bound(_runs_findable)
        with holder:
            if found:
                observed_view(kind, name, back)
            elif findable:
                missing()
            else:
                _no_runs_card()

    ui.timer(0, find, once=True)


def is_observed(kind: SectionKind, name: str) -> bool:
    """Whether runs of this project name a definition of *kind* called *name*."""
    root = served_project_root()
    project = get_project_name(root)
    with RunsQuery(_data_dir=resolve_data_dir()) as runs:
        found = runs.configuration_runs(project=project, kind=kind, definitions=(name,))
    return bool(of_repository(found, get_git_remote(root), named=project is not None))


def _runs_findable() -> bool:
    """Whether the project has a name or a git remote address to find its runs by."""
    root = served_project_root()
    return get_project_name(root) is not None or bool(get_git_remote(root))


def _no_runs_card() -> None:
    render_no_data_card(
        ui.column().classes("w-full"),
        title="No runs can be shown.",
        reason=(
            "This project has no name and no git remote address to find its runs by. "
            "Set `name:` in testerkit.yaml."
        ),
    )


def observed_view(kind: SectionKind, name: str, back: str) -> None:
    """The page of a definition that only runs and git know: it has no file."""
    page_header(
        name,
        badge="Observed",
        buttons=lambda: ui.button("Back", icon="arrow_back", on_click=partial(ui.navigate.to, back))
        .classes("testerkit-button")
        .props("flat"),
    )
    versions_view(kind, name)


class _View:
    def __init__(self, kind: SectionKind, name: str, holder: ui.element) -> None:
        self.kind: SectionKind = kind
        self.name = name
        self.holder = holder
        self.root = served_project_root()
        self.started = False
        self.history: History
        self.details: dict[str, Detail] = {}
        self.shown = 0
        self.picked = ""
        self.rows: dict[str, ui.element] = {}
        self.cells: dict[str, ui.element] = {}
        self.panel: SidePanel
        self.lines: ui.element
        self.more: ui.element

    # -- loading ----------------------------------------------------------------

    def _read(self) -> History:
        return load_history(
            self.kind, self.name, project_dir=self.root, data_dir=resolve_data_dir()
        )

    async def load(self) -> None:
        if self.started:
            return
        self.started = True
        with self.holder:
            render_skeleton(self.holder, "h-64")
        try:
            self.history = await run.io_bound(self._read)
        except Exception:  # the page says so and offers to try again
            _log.exception("The versions could not be loaded")
            self.holder.clear()

            async def again() -> None:
                self.started = False
                self.holder.clear()
                await self.load()

            load_failed(self.holder, "The versions could not be loaded.", again)
            return
        self.holder.clear()
        with self.holder:
            self._draw()
        await self._show_more(first=True)

    def _describe(self, keys: list[str]) -> dict[str, Detail]:
        return describe_versions(self.history, keys, project_dir=self.root)

    # -- the list ----------------------------------------------------------------

    def _draw(self) -> None:
        history = self.history
        if history.runs_not_findable:
            _no_runs_card()
        if not history.versions:
            if not history.runs_not_findable:
                self._empty()
            return
        self._summary()
        frame = el("div", "tk-config tk-versions")
        with frame:
            with el("div", "tk-list"):
                self.lines = el("div", "tk-cfg-file")
                self.more = ui.button(
                    "Older versions", on_click=partial(self._show_more, first=False)
                ).classes("testerkit-button")
                self.more.props("flat no-caps")
            backdrop = ui.element("button").classes("tk-backdrop")
            backdrop.props["type"] = "button"
            backdrop.props["aria-label"] = "Close version"
            self.panel = SidePanel(frame)
        backdrop.on("click", lambda _: self.panel.close())
        frame.on("keydown.escape", self.panel.close)

    def _empty(self) -> None:
        history = self.history
        if history.unsaved_runs:
            title = "No version can be shown."
            reason = (
                f"{counted(history.unsaved_runs, 'run')} used it, but their saved "
                "configuration is gone or cannot be read. Run the test again to see a new one."
            )
        elif history.unreadable:
            title = "A file can't be read, and no older version is known."
            reason = f"{history.unreadable}."
        elif history.git == "no_answer":
            title = "Git did not answer."
            reason = "No run used this file. Open the page again to read its history."
        elif history.path is None and self.kind != "project":
            title = "No run used a file with this name."
            reason = "Run a test with it, or check that this project has its runs."
        else:
            title = "No versions yet."
            reason = "Commit the file, or run a test with it, to see its first version."
        render_no_data_card(ui.column().classes("w-full"), title=title, reason=reason)

    def _summary(self) -> None:
        history = self.history
        commits = sum(v.source == "commit" for v in history.versions)
        other = len(history.versions) - commits
        saved = sum(bool(v.runs) for v in history.versions)
        runs_saved = f"The runs saved {counted(saved, 'version')}."
        without = {
            "no_git": "This project is not in git.",
            "no_commit": "This repository has no commit yet.",
            "no_answer": "Git did not answer, so no history is shown.",
            "submodule": "This file is in a git submodule, whose history is not read.",
            "outside": "This file is not part of the project's repository.",
        }
        if history.git in without:
            said = f"{without[history.git]} {runs_saved}"
        else:
            said = f"{counted(commits, 'commit')}"
            if other:
                said += f" and {counted(other, 'version')} that git does not have"
            said += "."
        if history.path is None and self.kind != "project" and history.git == "found":
            said = f"No file in this project. {said}"
        with el("p", "tk-cfg-sum"):
            text(said)
        notes = []
        if history.unreadable:
            then = (
                "runs that used it keep lines of their own"
                if any(v.current for v in history.versions)
                else "no version is marked Current"
            )
            notes.append(f"{history.unreadable}, so {then}.")
        if history.unsaved_runs:
            notes.append(
                f"{counted(history.unsaved_runs, 'run')} of this project cannot be placed: "
                "no saved configuration that can be read."
            )
        if history.history_cut:
            notes.append("The history here is incomplete, so older commits are not shown.")
        if history.indexing:
            notes.append("The results list is still being built, so runs may be missing.")
        for note in notes:
            ui.label(note).classes("text-sm text-muted mb-1")

    def _row(self, version: Version) -> None:
        history = self.history
        title, sub = _title(history, version)
        with self.lines:
            row = hit("tk-ver-row", lambda: None)
            with row:
                el("span", f"tk-ver-dot {_dot(history, version)}")
                with el("span", "tk-ver-t"):
                    with el("span", "tk-ver-name"):
                        text(title, "tk-cfg-b")
                        if version.current:
                            el("span", "tk-ver-current", "Current")
                    el("span", "tk-mute tk-ver-sub", sub)
                self.cells[version.key] = el("span", "tk-cfg-d tk-ver-c")
                ui.html(_ticks(version), sanitize=False, tag="span").classes("tk-ver-sp")
                with el("span", "tk-ver-u"):
                    if version.runs:
                        said, failed = _used(version)
                        text(said)
                        if failed:
                            el("span", "tk-ver-fail", f"{failed} failed")
                    else:
                        el("span", "tk-mute", "No runs")
        row.mark(f"version-{version.source}")
        row.on("click", partial(self._pick, version.key, True))
        self.rows[version.key] = row

    async def _show_more(self, *, first: bool) -> None:
        if not self.history.versions:
            return
        page = self.history.versions[self.shown : self.shown + _PAGE]
        self.shown += len(page)
        for version in page:
            self._row(version)
        self.more.set_visibility(self.shown < len(self.history.versions))
        keys = [v.key for v in page]
        found = await run.io_bound(self._describe, keys)
        self.details.update(found)
        for version in page:
            self._change_cell(version)
        if first:
            await self._pick(keys[0], False)

    def _change_cell(self, version: Version) -> None:
        cell = self.cells[version.key]
        detail = self.details.get(version.key)
        with cell:
            if version.removed:
                text("File removed", "tk-mute")
            elif detail is None or detail.problem == "unreadable":
                text("Cannot be read", "tk-mute")
            elif detail.changes:
                _change(detail.changes[0], len(detail.changes) - 1)
            elif detail.hidden:
                text(HIDDEN_VALUE, "tk-mute")
            elif detail.compared:
                text("Same settings", "tk-mute")
            elif detail.problem:
                text("The version before cannot be read", "tk-mute")
            else:
                text("First version", "tk-mute")

    # -- the panel ---------------------------------------------------------------

    async def _pick(self, key: str, opened: bool) -> None:
        version = self.history.version(key)
        if version is None:
            return
        for other, row in self.rows.items():
            row.classes(add="tk-on") if other == key else row.classes(remove="tk-on")
        self.picked = key
        title = _title(self.history, version)[0]
        tabs = [PanelTab(key="settings", label="Settings")]
        if not version.removed:
            tabs.append(PanelTab(key="yaml", label="YAML", scrolls=True))
        label = "Units" if version.units_unknown else f"Units {len(version.units)}"
        tabs.append(PanelTab(key="units", label=label))
        with self.holder:
            bodies = self.panel.show(title, tabs)
            with bodies["settings"]:
                self._settings_tab(version)
            with bodies["units"]:
                self._units_tab(version)
            if opened:
                self.panel.open()
                ui.run_javascript(PICKED_ABOVE_SHEET)
        if version.removed:
            return
        written, reusable = await run.io_bound(
            lambda: (
                version_text(self.history, key, project_dir=self.root),
                reusable_text(self.history, key, project_dir=self.root),
            )
        )
        if self.picked != key:
            return
        with bodies["yaml"]:
            self._yaml_tab(version, written)
        with self.panel.element:
            self._actions(version, reusable)

    def _settings_tab(self, version: Version) -> None:
        history = self.history
        detail = self.details.get(version.key)

        def in_git() -> None:
            if version.source == "commit":
                if c := version.commit:
                    text(f"{c.commit}, {c.author}, {_day(c.date)}: {c.message}")
                else:
                    text("This clone's history starts here: the commit is not known")
            elif version.missing_commit:
                text(f"The runs name commit {version.missing_commit}, which is not here")
            elif version.sha:
                text(f"Not committed. Commit before it: {version.sha[:7]}")
            else:
                text("Not committed")

        def in_runs() -> None:
            if not version.runs:
                text("No run used it")
                return
            said = [counted(version.runs, "run")]
            if not version.units_unknown:
                said.append(counted(len(version.units), "unit"))
            text(f"{', '.join(said)}, {_day(version.first)} to {_day(version.last)}")

        def by() -> None:
            text("Not known without git")

        named = [("In git", in_git)] if history.git == "found" else [("Changed by", by)]
        facts([*named, ("In the runs", in_runs)])
        if number := version.uncommitted_runs:
            was = "was" if number == 1 else "were"
            ui.label(
                f"{number} of these runs {was} not committed, with the same settings as this "
                "version."
            ).classes("tk-cfg-note tk-mute")
        if version.hidden or (detail is not None and detail.hidden):
            ui.label(f"{HIDDEN_VALUE}.").classes("tk-cfg-note tk-mute")
        if version.removed:
            ui.label("This commit removed the file. The runs before it still show what they used.")
            return
        if detail is None:
            return
        if detail.problem == "unreadable":
            ui.label("This version cannot be read by this release.")
        elif detail.changes:
            before = history.version(version.previous or "")
            label = before.commit.commit if before and before.commit else "Before"
            changes_table(detail.changes, label, "This version")
        elif detail.compared and not detail.hidden:
            ui.label("The settings are the same as in the version before.")
        elif not detail.compared:
            if detail.problem == "previous_unreadable":
                ui.label("The version before cannot be read, so nothing is compared.").classes(
                    "tk-cfg-note tk-mute"
                )
            ui.label("The settings that are not defaults:").classes("tk-cfg-note tk-mute")
            settings_list(detail.settings)

    def _yaml_tab(self, version: Version, written: VersionText) -> None:
        if written.text is None:
            ui.label(f"{written.why_not}.")
            return
        if version.source == "saved":
            note = f"{version.path}, as the run saved it"
        else:
            at = f" at {version.commit.commit}" if version.commit else ""
            note = f"{version.path}{at}"
        with el("div", "tk-cfg-note tk-mute"):
            words(note)
        with el("pre", "tk-cfg-pre tk-mono"):
            for line in written.text.splitlines():
                el("span", "", line or " ")

    def _units_tab(self, version: Version) -> None:
        if version.units_unknown:
            ui.label("Some runs gave no serial number, so not all units are known.").classes(
                "tk-cfg-note tk-mute"
            )
        if not version.units:
            if not version.runs:
                ui.label("No run used this version.").classes("tk-mute")
            return
        units = sorted(version.units, key=lambda u: not u.failed)
        box = el("div", "tk-ver-units")
        more = ui.button().classes("testerkit-button").props("flat no-caps")
        shown = [0]

        def show() -> None:
            count = _UNITS if not shown[0] else 3 * _UNITS
            with box:
                for unit in units[shown[0] : shown[0] + count]:
                    with el("div"):
                        label = unit.serial_number or "No serial number"
                        if unit.part_number:
                            label = f"{label} ({unit.part_number})"
                        ui.link(label, f"/results/{quote(unit.run_id)}?tab=Configuration").classes(
                            "text-accent hover:underline"
                        )
                        el(
                            "span",
                            "tk-ver-fail" if unit.failed else "tk-mute",
                            unit.outcome or "no outcome",
                        )
            shown[0] = min(shown[0] + count, len(units))
            more.set_text(f"Show more ({len(units) - shown[0]})")
            more.set_visibility(shown[0] < len(units))

        more.on_click(show)
        show()

    def _actions(self, version: Version, reusable: VersionText) -> None:
        history = self.history
        sequence = ""
        if self.kind == "profile":
            sequence = next(
                (e.config.sequence or "" for e in scan_profiles().items if e.id == self.name), ""
            )
        editable = history.path is not None and (self.kind != "profile" or sequence)
        if not editable:
            return
        url = editor_url(self.kind, self.name, sequence=sequence)
        if not version.current and reusable.text is None and not reusable.why_not:
            return
        with el("div", "tk-ver-acts"):
            if version.current:
                ui.button("Open in the editor", on_click=partial(ui.navigate.to, url)).classes(
                    "testerkit-button"
                ).props("outline no-caps")
            elif reusable.text is None:
                ui.label(f"Cannot be used: {reusable.why_not}.").classes("tk-cfg-note tk-mute")
            else:
                ui.button(
                    "Use this version",
                    on_click=partial(self._use, version, reusable.text, url),
                ).classes("testerkit-button").props("color=primary no-caps")

    def _use(self, version: Version, content: str, url: str) -> None:
        """Fill the editor with the version's settings; the editor saves, or not."""
        kind = self.kind
        id = "testerkit" if kind == "project" else self.name
        title = _title(self.history, version)[0]
        workspace: Workspace = session.workspace(self.root)
        try:
            workspace.reread()
            changed = workspace.replace_text(kind, id, content, f"Use the version {title}")
        except ValueError as exc:  # a ConfigError is one
            ui.notify(str(exc), type="negative")
            return
        session.mark_unsaved(bool(workspace.changed()))
        if changed:
            session.say_next(f"Filled in from “{title}”. Nothing is saved yet", undo=True)
        else:
            session.say_next("The file already holds this version", undo=False)
        ui.navigate.to(url)
