"""What every editor page does: the rows and the panel, the changes to them, New and file
rename, undo, the problem list, and saving.

A kind of file subclasses :class:`EditorPage`; the package docstring says what it states.
The page is built once and then kept up to date: the list or the panel is built anew only
when what it holds changes, so a field being typed in is left alone.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from nicegui import run, ui

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import (
    EditorProblem,
    FileSave,
    PartialSaveError,
    SaveBlockedError,
    Workspace,
)
from testerkit.schema_export import FileType
from testerkit.ui.editor import session
from testerkit.ui.editor.changes import FileEditor, impossible, in_view, repairable
from testerkit.ui.editor.controls import Field, button, not_received
from testerkit.ui.editor.dialogs import FileDiff, Problem, problem_list, save_dialog, yaml_html
from testerkit.ui.editor.elements import el, hit, said
from testerkit.ui.editor.frame import EditorFrame, PanelTab, Tab
from testerkit.ui.editor.hidden import PROJECT_FILE, Hidden, hidden_for
from testerkit.ui.editor.keeping import keeping, redrawn
from testerkit.ui.editor.references import unsaved_users, wire_key
from testerkit.ui.editor.values import Refused, some
from testerkit.ui.shared import branch
from testerkit.ui.shared.components import config_error_card, push_url_state

# Seconds; a link preview or curl fetches a page and never connects.
_CONNECTS_WITHIN = 30
_WAIT = "Saving. Nothing can be changed until it is done."
_ICONS = ("part", "fixture", "station", "instrument", "asset", "sequence")
# Enter goes to the same cell of the next row, and stays where there is none.
_KEYS = """<script>
document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  const cell = event.target.closest?.(".tk-list .tk-kr [data-col]");
  if (!cell) return;
  const column = '[data-col="' + cell.dataset.col + '"]';
  const all = [...cell.closest(".tk-list").querySelectorAll(column)];
  all[all.indexOf(cell) + 1]?.querySelector("input")?.focus();
});
</script>"""
_FOCUS = "<script>window.addEventListener('focus', () => emitEvent('tk_focus'));</script>"
_NAME_IT = "requestAnimationFrame(() => document.querySelector('.tk-tn input')?.select())"
# The picked row, else what adds one; a list drawn twice, wide and narrow, has one of each.
_FOCUS_ROW = """requestAnimationFrame(() => requestAnimationFrame(() => {
  const seen = (what) => [...document.querySelectorAll(".tk-list " + what)]
    .find((el) => el.getClientRects().length);
  (seen(":is(.tk-kr.tk-on button, .tk-pinr.tk-on, th.tk-on button)")
    || seen(":is(.tk-addrow, .tk-secadd, .tk-add)"))?.focus();
}));"""
_ROW_CLICK = "(e) => { if (!e.target.closest('button, input, .q-field')) emit(); }"
# Columns or lines go to the page; one value stays the field's to take.
_PASTE = (
    "(e) => { const t = e.clipboardData.getData('text').replace(/[\\r\\n]+$/, '');"
    " if (/[\\t\\n]/.test(t)) { e.preventDefault(); emit(t); } }"
)


class EditorPage:
    """One editor page. A row or item of it has a key; ``selected`` is the one in the panel,
    ``"settings"`` the file itself.

    A kind states the attributes below and the methods under "what a kind states".
    """

    kind: FileType
    folder: str
    """The project's folder of the kind's files, such as ``parts``."""
    route: str
    """The path its pages are under, such as ``/parts``."""
    title: str
    hint: str
    phone_hint: str
    new_stem: str
    new_content: dict[str, Any]
    new_note: str
    one_file: bool = True
    """Whether the page shows the one file picked in the top bar. When not, every file of the
    kind is a row of the list, its key is the file's name, and the page has no picker."""
    can_new: bool = True
    """Whether the page offers New. Not for a kind whose new, empty file it cannot fill."""
    has_column: bool = False
    """Whether the page has a column left of the list; :meth:`draw_column` fills it."""
    checks_on_open: bool = False
    """Whether the files are checked when the page opens, also without a change: for a page
    that shows what only the check knows."""

    wide = False
    """Whether the page's notes are about testerkit.yaml, see :class:`~.hidden.Hidden`."""

    def __init__(self, id: str, root: Path, tab: str, select: str) -> None:
        self.id, self.root = id, root
        self.tab = tab
        self.selected = select
        self.ws: Workspace
        self.opened = False
        self._renamed: dict[str, str] = {}
        """By key, the key the same item had before a rename, and after it: for undo."""
        self.problems: list[EditorProblem] = []
        self.rows: dict[str, ui.element] = {}
        self._list_key: Any = None
        self._panel_key: Any = None
        self._shown: str | None = None
        self._panels = 0
        """Counts the items the panel has shown, so the browser knows a redraw of one item."""
        self._list_sync: list[Callable[[], None]] = []
        self._panel_sync: list[Callable[[], None]] = []
        self._saving = False
        self._branch_shown: tuple[str, str] | None = None
        self.pending = False
        """Whether a check is running, so what the last one found may be out of date."""
        self.on_disk: set[str] = set()
        """The ids of the files there are."""

    # -- what a kind states ---------------------------------------------------

    def disk_ids(self) -> set[str]:
        """The ids of the kind's files on disk, broken ones included."""
        raise NotImplementedError

    def broken(self) -> list[Any]:
        """Why this page's file does not load; empty when it does."""
        raise NotImplementedError

    def read(self) -> None:
        """Take what is shown from the workspace, after every change."""
        raise NotImplementedError

    def tabs(self) -> list[Tab]:
        """The tabs over the list; none for a kind with one list."""
        return []

    def tabs_note(self) -> str:
        return ""

    def description(self) -> str:
        return ""

    def first(self, tab: str) -> str:
        """The key to show on a tab when nothing is picked."""
        raise NotImplementedError

    def list_key(self) -> Any:
        """What the list holds; it is drawn anew when this changes."""
        raise NotImplementedError

    def draw_list(self) -> None:
        """Draw the rows, with :meth:`row`; keep them current with :meth:`on_list`."""
        raise NotImplementedError

    def draw_column(self) -> None:
        """Fill the column left of the list. Called once, with the page read."""

    def sync_column(self) -> None:
        """Bring the column up to date after a change."""

    def selection(self) -> str:
        """``selected``, or what takes its place when that is gone."""
        return self.selected

    def panel_key(self, key: str) -> Any:
        """What the panel of ``key`` holds; it is drawn anew when this changes."""
        raise NotImplementedError

    def draw_panel(self, key: str) -> None:
        """Draw the panel of ``key`` with :meth:`show`; keep it current with :meth:`on_panel`."""
        raise NotImplementedError

    def editor(self) -> FileEditor:
        """What makes the changes to the file."""
        raise NotImplementedError

    def named_by(self, id: str) -> list[str]:
        """The places that name this file, which a rename would break."""
        return []

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        """Where a problem is: the tab, the key and the name of its item (both empty when it
        is about the file)."""
        return self.tab, "settings", ""

    def ready(self) -> None:
        """Called once the page is first drawn."""

    def file_notes(self) -> list[str]:
        """What is wrong with another file than the one edited, one line each."""
        return []

    def ask(self) -> Any:
        """What a check asks of the workspace. It runs in a worker thread."""
        return self.ws.problems()

    def take(self, answer: Any) -> list[EditorProblem]:
        """Keep what a page shows of the answer of :meth:`ask`; the problems in it."""
        return answer

    def hidden(self) -> Hidden:
        """What is not to be shown: every editor shows messages about every unsaved file."""
        workspace = getattr(self, "ws", None)
        return hidden_for(workspace) if workspace else Hidden()

    def _masked(self, problems: list[EditorProblem]) -> list[EditorProblem]:
        hidden = self.hidden()
        masked = []
        for p in problems:
            wide = Path(p.file).name == PROJECT_FILE
            update = {
                "field": p.field and hidden.text(p.field, wide=wide),
                "problem": hidden.text(p.problem, wide=wide),
                "fix": p.fix and hidden.text(p.fix, wide=wide),
            }
            masked.append(p.model_copy(update=update))
        return masked

    def _mask_notes(self) -> None:
        """Every line under the list goes through :meth:`hidden`."""

        def mask(text: str) -> str:
            return self.hidden().text(text, wide=self.wide)

        note = self.frame.note
        changed, refused, to_repair = note.changed, note.refused, note.to_repair
        note.changed = lambda text, *, undo=True: changed(mask(text), undo=undo)  # type: ignore[method-assign]
        note.refused = lambda reason: refused(mask(reason))  # type: ignore[method-assign]
        note.to_repair = lambda reason: to_repair(mask(reason))  # type: ignore[method-assign]

    # -- the page -------------------------------------------------------------

    def build(self, files: list[str]) -> None:
        ui.add_body_html(_KEYS)
        ui.add_body_html(_FOCUS)
        # here, not later: a listener added after the page is drawn makes the whole of it anew
        ui.on("tk_focus", lambda _: self.focused())
        self.frame = EditorFrame(
            title=self.title,
            kind=self.kind.capitalize(),
            files=files if self.one_file else None,
            file=self.id,
            hint=self.hint,
            phone_hint=self.phone_hint,
            tab=self.tab,
            on_file=self._open,
            on_settings=self._settings if self.one_file else None,
            on_new=self.new_file if self.can_new else None,
            on_undo=self.undo,
            on_redo=self.redo,
            on_save=self.save,
            on_tab=self._tab,
            on_problems=self._list_problems,
            column=self.has_column,
        )
        self._mask_notes()

    def cannot_open(self, broken: list[Any]) -> None:
        """Say why this file is not shown, and what to do."""
        with self.frame.list, el("div", "tk-empty"):
            if broken:
                config_error_card(self.shortened(broken))
                ui.label("Correct the file in a text editor, then reload this page.")
            else:
                with el("h3"):
                    ui.label(f"There is no {self.kind} {self.id}.")
                ui.label("Pick one from the file list above, or make a new one.")
            ui.link(f"← Back to {self.title}", self.route)

    def start(self, *, created: bool) -> None:
        self.checks = session.Problems(
            self.ws, self.frame.element, self._checked, self._check_failed, self.ask
        )
        self.read()
        self.opened = True
        if not self.selected:
            self.selected = self.first(self.tab)
        self.pending = self.checks_on_open or bool(self.ws.changed())
        self.render()
        if self.frame.column is not None:
            with self.frame.column:
                self.draw_column()
        if created:
            self.frame.note.changed(self.new_note)
            self.frame.panel.open()
            ui.run_javascript(_NAME_IT)  # the cursor in the file's name
        if self.pending:
            self.checks.check()
        self.show_moved()
        if here := branch.label():
            here.on_change.append(self.focused)
        self.ready()

    def say_impossible(self) -> None:
        """Name the value to repair, when a file the page shows holds one."""
        ids = [self.id] if self.one_file else self.files()
        found = [e for id in ids for e in impossible(self.ws, self.kind, id)]
        if found:
            more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
            first = found[0]
            self.frame.note.to_repair(f"{first.file}, {first.field}: {in_view(first)}{more}")

    def files(self) -> list[str]:
        """The files there are, with the unsaved new names and without the old ones."""
        changes = [f for f in self.ws.changed() if f.kind == self.kind]
        gone = {f.id for f in changes if f.change == "deleted"}
        made = {f.id for f in changes if f.change != "deleted"}
        picked = {self.id} if self.one_file else set()
        return sorted((self.on_disk - gone) | made | picked)

    def url(self, id: str) -> str:
        return f"{self.route}/{quote(id)}/edit" if self.one_file else f"{self.route}/edit"

    def short(self, text: str, *, wide: bool | None = None) -> str:
        """A message as it is shown: its paths as seen from the project."""
        text = text.replace(f"{self.root.resolve()}{os.sep}", "")
        return self.hidden().text(text, wide=self.wide if wide is None else wide)

    def shortened(self, problems: list[Any]) -> list[Any]:
        """Problems of files that do not load, with their paths as seen from the project."""
        shortened = []
        for p in problems:
            wide = Path(p.file).name == PROJECT_FILE
            update = {
                "file": self.short(p.file, wide=wide),
                "field": p.field and self.short(p.field, wide=wide),
                "problem": self.short(p.problem, wide=wide),
                "fix": p.fix and self.short(p.fix, wide=wide),
            }
            shortened.append(p.model_copy(update=update))
        return shortened

    def apply(
        self, change: Callable[[Any], Any], follow: Callable[[Any], str] | None = None
    ) -> Any:
        """Make one change with :meth:`editor`; say what it did, or why not. ``follow`` gives
        the key the picked item has afterwards, when the change renames it."""
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if self._saving:
                self.frame.note.refused(_WAIT)
                self.render()
                return None
            read = self.look_again()
            if read and self._gone(read):
                return None
            editing = self.editor()
            before = f"{read}. " if read else ""
            try:
                result = change(editing)
            except Refused as refused:
                self.frame.note.refused(f"{before}{refused}")
                result = None
            except ConfigError as exc:
                said = f"{exc.problem}. {exc.fix or ''}".strip()
                self.frame.note.refused(self.short(before + said))
                result = None
            except (IndexError, KeyError):
                if not read:
                    raise
                self.frame.note.refused(f"{before}What you changed is not there any more.")
                result = None
            else:
                if editing.said:
                    self.frame.note.changed(before + editing.said)
                elif read:
                    self.frame.note.changed(read, undo=False)
                key = follow(result) if follow else ""
                if key:
                    self._followed(self.selected, key)
                    self.selected = self._shown = key  # the same item under another name
            self._changed()
            return result

    def _followed(self, old: str, new: str) -> None:
        self._renamed[old], self._renamed[new] = new, old

    def _changed(self) -> None:
        self.read()
        if self.one_file:
            self.frame.set_files(self.files(), self.id)
        self.pending = True
        self.render()
        self.sync_column()
        session.mark_unsaved(bool(self.ws.changed()))
        self._sync_branch()
        self.checks.check()

    # -- files changed outside --------------------------------------------------

    def look_again(self) -> str:
        """Read again what changed outside and has no unsaved changes here; the sentence that
        says so, empty when there was none. Each changed file that keeps unsaved changes gets
        its line."""
        paths = self.ws.reread()
        self.show_moved()
        if not paths:
            return ""
        self.on_disk = self.disk_ids()
        if not self.one_file or self._exists():
            self.read()
        names = ", ".join(self._name_of(path) for path in paths)
        return f"{names} changed outside and {'was' if len(paths) == 1 else 'were'} read again"

    def focused(self) -> None:
        """The page got the focus back."""
        if not self.opened or self._saving:
            return
        with self.frame.element:
            read = self.look_again()
            if read and not self._gone(read):
                self._changed()
                self.frame.note.changed(read, undo=False)

    def _gone(self, said: str) -> bool:
        """Whether the shown file is one that went; the page then leaves it."""
        if not self.one_file or self._exists():
            return False
        session.say_next(said)
        # the page of a file that no longer loads says why
        there = store.definition_path(self.kind, self.id, self.root)[1]
        ui.navigate.to(self.url(self.id) if there else self.route)
        return True

    def _branch_moved(self) -> tuple[str, str] | None:
        here = branch.label()
        return here.moved() if here else None

    def _sync_branch(self) -> None:
        """Show or take away the line about the branch after the unsaved changes changed."""
        if self._branch_moved() != self._branch_shown:
            self.show_moved()

    def show_moved(self) -> None:
        self._branch_shown = self._branch_moved()
        with redrawn(self.frame.moved):
            if self._branch_shown:
                started, now = self._branch_shown
                with el("div"):
                    ui.label(
                        f"The branch changed from {started} to {now}. "
                        "Your unsaved changes are kept."
                    )
            for note in self.file_notes():
                with el("div").mark("file-note"):
                    said(self.hidden().text(note, wide=self.wide))
            for path in self._moved():
                with el("div"):
                    name = self._name_of(path)
                    ui.label(f"{name} changed on disk. Your unsaved changes are kept.")
                    button("Read it again", lambda _=None, p=path: self._ask_drop(p), small=True)

    def _name_of(self, path: Path) -> str:
        return self.short(str(path.resolve()))

    def _dropped_too(self, paths: list[Path]) -> str:
        """The files that lose their unsaved changes along with those of ``paths``, named."""
        more = [p for path in paths for p in self.ws.dropped_with(path) if p not in paths]
        return " and ".join(dict.fromkeys(self._name_of(p) for p in more))

    def _ask_drop(self, path: Path) -> None:
        with self.frame.element, ui.dialog().classes("tk-dialog") as dialog:
            with ui.card().classes("tk-card"):
                with el("h2"):
                    ui.label(f"Read {self._name_of(path)} again?")
                also = self._dropped_too([path])
                said = (
                    f" So are those to {also}: one change went into them together." if also else ""
                )
                ui.label(
                    f"Your unsaved changes to this file are dropped.{said} Changes to other "
                    "files are kept."
                ).classes("tk-path")
                with el("div", "tk-actions"):
                    button("Keep my changes", dialog.close)
                    button("Drop its changes", lambda: self._discard([path]), primary=True)
        dialog.open()

    def undo(self) -> None:
        if self.opened and not self._saving:
            self._reread_first()
            files = self.ws.step_files()
            self._step(self.ws.undo(), files, "Took back a change to")

    def _reread_first(self) -> None:
        with self.frame.element:
            if read := self.look_again():
                self._changed()
                self.frame.note.changed(read, undo=False)

    def redo(self) -> None:
        if self.opened and not self._saving:
            self._reread_first()
            files = self.ws.step_files(redo=True)
            self._step(self.ws.redo(), files, "Made again a change to")

    def _step(self, label: str | None, files: list[tuple[FileType, str]], said: str) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if label is None:
                return
            if not self.one_file or self._exists():
                shown = {self.id} if self.one_file else set(self.files())
                others = [(k, i) for k, i in files if k != self.kind or i not in shown]
                if others:
                    paths = [store.definition_path(k, i, self.root)[0] for k, i in others]
                    names = ", ".join(self.short(str(p.resolve())) for p in paths)
                    self.frame.note.changed(f"{said} {names}", undo=False)
                else:
                    self.frame.note.clear()
                picked = self.selected
                self._changed()
                other = self._renamed.get(picked)
                if other and (self.selected != picked or (self.rows and picked not in self.rows)):
                    self.selected = other  # the rename was taken back, or made again
                    self.render_list()
                    self.render_panel()
                return
            session.mark_unsaved(bool(self.ws.changed()))
            found = self.ws.current_id(self.kind, self.id)  # the step renamed this very file
            ui.navigate.to(f"{self.url(found)}?select=settings" if found else self.route)

    def _exists(self) -> bool:
        try:
            self.ws.content(self.kind, self.id)
        except ConfigError:
            return False
        return True

    # -- drawing --------------------------------------------------------------

    def render(self) -> None:
        shown = f"{self.kind.capitalize()} {self.id}" if self.one_file else self.title
        ui.page_title(f"{shown} · TesterKit")
        self.frame.set_tabs(self.tabs(), self.tab, note=self.tabs_note())
        self.frame.set_description(self.description())
        self.render_list()
        self.render_panel()
        self.render_state()

    def render_state(self) -> None:
        changed = bool(self.ws.changed())
        new = [p for p in self.problems if not p.existed_before]
        self.frame.set_state(
            can_undo=self.ws.can_undo and not self._saving,
            can_redo=self.ws.can_redo and not self._saving,
            can_save=changed and not new and not self._saving,
            save_hint="Finish what is left first" if new else "Nothing changed",
            left=len(new),
        )

    def render_list(self) -> None:
        key = self.list_key()
        if key != self._list_key:
            self._list_key = key
            self._list_sync, self.rows = [], {}
            with redrawn(self.frame.list):
                self.draw_list()
                for sync in self._list_sync:
                    sync()
        else:
            for sync in self._list_sync:
                sync()
        for name, row in self.rows.items():
            picked = name == self.selected
            row.classes(add="tk-on") if picked else row.classes(remove="tk-on")

    def render_panel(self) -> None:
        key = self.selection()
        other = key != self._shown
        if other:
            self._shown = key
            self._panels += 1
            self.frame.panel.element.props["data-item"] = str(self._panels)
            self.frame.panel.element.update()
        new = self.one_file and key == "settings" and self.ws.is_new(self.kind, self.id)
        holds = (key, self.panel_key(key), new)
        if holds != self._panel_key:
            self._panel_key = holds
            self._panel_sync = []
            with keeping(self.frame.panel.element, other_item=other):
                self.draw_panel(key)
                for sync in self._panel_sync:
                    sync()
        else:
            for sync in self._panel_sync:
                sync()

    def new_item(self) -> None:
        """The next panel is of another item, also when its key stays the same."""
        self._shown = None

    def focus_row(self) -> None:
        """Put the focus on the name of the picked row, once it is drawn; with no row left, on
        the line that adds one."""
        # not ``ui.run_javascript``: the button that was pressed may be gone with the redraw
        self.frame.element.client.run_javascript(_FOCUS_ROW)

    def on_list(self, sync: Callable[[], None]) -> None:
        self._list_sync.append(sync)

    def on_panel(self, sync: Callable[[], None]) -> None:
        self._panel_sync.append(sync)

    def row(self, key: str, classes: str = "") -> ui.element:
        """A row of the list that shows ``key`` when tapped."""
        row = el("div", f"tk-kr {classes}".strip())
        row.on("click", lambda _: self.pick(key), js_handler=_ROW_CLICK)
        self.rows[key] = row
        return row

    def cell(self, key: str, field: Field, paste: Callable[[str], Any] | None = None) -> None:
        """Make a field a cell of the row of ``key``. Columns or lines pasted into it go to
        ``paste`` when given."""
        field.element.on("focus", lambda _: self.select(key))
        if paste is not None:
            field.element.on("paste", lambda e: paste(str(e.args)), js_handler=_PASTE)

    # -- picking ---------------------------------------------------------------

    def select(self, key: str) -> None:
        """Show this item in the panel."""
        if self.opened and key != self.selected:
            self.selected = key
            self.render_list()
            self.render_panel()

    def pick(self, key: str) -> None:
        """A tap on a row: on a phone the panel opens over the list, or closes again."""
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if key == self.selected and self.frame.panel.is_open:
                self.frame.panel.close()
                return
            self.select(key)
            self.frame.panel.open()

    def _tab(self, key: str) -> None:
        if not self.opened:
            return
        self.tab = key
        self.selected = self.first(key)
        first = self.tabs()[0].key
        push_url_state(self.url(self.id), {"tab": key if key != first else ""})
        self.render_list()
        self.render_panel()

    def _settings(self) -> None:
        if not self.opened:
            return
        self.select("settings")
        self.frame.panel.open()

    def _open(self, id: str) -> None:
        if id != self.id:
            ui.navigate.to(self.url(id))

    # -- files -----------------------------------------------------------------

    def new_file(self) -> None:
        """A new, unsaved file of the kind, shown to be named and filled. A list page calls
        this too, with only ``ws`` set."""
        if self._saving:
            return
        taken = self.disk_ids() | {f.id for f in self.ws.changed() if f.kind == self.kind}
        number = 1
        while True:
            name = self.new_stem if number == 1 else f"{self.new_stem}_{number}"
            number += 1
            if name in taken:
                continue
            try:
                self.ws.new(self.kind, name, dict(self.new_content))
            except ConfigError:
                continue
            break
        session.mark_unsaved(True)
        if self.one_file:
            ui.navigate.to(f"{self.url(name)}?select=settings&new=1")
            return
        with self.frame.element:
            self._changed()
            self.frame.note.changed(self.new_note)
            self.pick(name)

    def rename_file(self, text: str) -> None:
        """Give the shown file, or the picked row's, another name."""
        with self.frame.element:  # what was clicked may be rebuilt on the way
            read = self.look_again()
            if read and self._gone(read):
                return
            editing = self.editor()
            try:
                if self._saving:
                    raise Refused(_WAIT)
                new = editing.rename_file(text, self.named_by(editing.id))
            except Refused as refused:
                self.frame.note.refused(str(refused))
                new = editing.id
            if new != editing.id:
                session.mark_unsaved(bool(self.ws.changed()))
                # no page load: what is typed into the next field meanwhile stays
                if self.one_file:
                    self.id, self.selected = new, "settings"
                    push_url_state(self.url(new), {"select": "settings"})
                else:
                    self._followed(editing.id, new)
                    self.selected = self._shown = new
                self.frame.note.changed(editing.said)
                self._panel_key = None  # the title is the new name
                self._changed()
                return
            self.redraw_panel()  # put the old name back in the title

    def redraw_panel(self) -> None:
        self._panel_key = None
        self.render_panel()

    # -- the panel -------------------------------------------------------------

    def show(
        self,
        title: str,
        tabs: list[tuple[str, str]],
        icon: str,
        on_rename: Callable[[str], Any] | None,
        sub: str = "",
    ) -> dict[str, ui.element]:
        """The panel's title and tabs, with a YAML tab after them; the container of each."""
        bodies = self.frame.panel.show(
            title,
            [PanelTab(key=k, label=v) for k, v in tabs]
            + [PanelTab(key="yaml", label="YAML", scrolls=True)],
            icon=icon,
            sub=sub,
            on_rename=on_rename,
            name_label="File name" if on_rename == self.rename_file else "Name",
        )
        file_panel = self.one_file and on_rename == self.rename_file
        if file_panel and self.ws.is_new(self.kind, self.id):
            self.drop_button(self.drop_new)
        return bodies

    def drop_new(self) -> None:
        """Take away this file, which was never saved; other changes stay."""
        with self.frame.element:
            if self._saving:
                self.frame.note.refused(_WAIT)
                return
            users = unsaved_users(self.ws, self.kind, self.id)
            if users:
                self.frame.note.refused(
                    f"{self.id} is used by {some(users)}. Take it out there first."
                )
                return
            others = [name for name in self.files() if name != self.id]
            self.ws.delete(self.kind, self.id)
            session.mark_unsaved(bool(self.ws.changed()))
            session.say_next(f"Dropped {self.id}", undo=True)
            ui.navigate.to(f"{self.url(others[0])}?select=settings" if others else self.route)

    def delete_button(self, label: str, on_click: Callable[[], Any]) -> None:
        assert self.frame.panel.actions is not None
        with self.frame.panel.actions:
            button(
                icon="del",
                label=label,
                on_click=lambda: self._deleted(on_click),
                ghost=True,
                small=True,
            )

    def _deleted(self, delete: Callable[[], Any]) -> None:
        """Run ``delete``; the keyboard then goes on at the row beside what went."""
        with self.frame.element:  # the button that was pressed goes with the redraw
            before, key, panel = list(self.rows), self.selected, self._panel_key
            delete()
            left = list(self.rows)
            if left == before and self._panel_key == panel:
                return  # nothing went
            if key in before and left:
                self.selected = key if key in left else left[min(before.index(key), len(left) - 1)]
                self.render_list()  # the editor may have picked another on the way
                self.render_panel()
            self.frame.panel.close()
            self.focus_row()

    def drop_button(self, on_click: Callable[[], Any]) -> None:
        """The button, in words, that takes away a file never saved."""
        assert self.frame.panel.actions is not None
        with self.frame.panel.actions:
            then = on_click if self.one_file else lambda: self._deleted(on_click)
            button("Drop this new file", then, ghost=True, small=True)

    def yaml_view(
        self, body: ui.element, lines: Callable[[str], range] = lambda _: range(0)
    ) -> None:
        """The file's text as a save would write it; the lines ``lines`` gives stand out."""
        with body:
            view = ui.html("", sanitize=False).classes("tk-diff tk-yaml")

        def sync() -> None:
            editing = self.editor()
            text = self.ws.text(editing.kind, editing.id)
            view.content = yaml_html(text, lines(text))

        self.on_panel(sync)

    def add_line(self, text: str, on_click: Callable[[], Any]) -> None:
        """The line under a list that adds one more."""
        with hit("tk-addrow", on_click):
            ui.label(text)

    # -- problems and saving ---------------------------------------------------

    def _checked(self, answer: Any) -> None:
        self.pending = False
        self.problems = self._masked(self.take(answer))
        for sync in [*self._list_sync, *self._panel_sync]:
            sync()
        self.render_state()

    def _check_failed(self, reason: str) -> None:
        self.pending = False
        self.frame.note.refused(f"The changes could not be checked: {reason}")

    def _list_problems(self) -> None:
        def shown(problem: EditorProblem) -> Problem:
            name = self.place(problem)[2]
            text = f"{name}: {problem.problem}" if name else problem.problem
            kind = Path(problem.file).parts[0].removesuffix("s")
            return Problem(
                text=text, file=Path(problem.file).stem, kind=kind if kind in _ICONS else None
            )

        found = self.problems
        new = [p for p in found if not p.existed_before]
        old = [p for p in found if p.existed_before]
        items = [shown(p) for p in new]
        before = [shown(p) for p in old]
        listed = dict(zip(map(id, [*items, *before]), [*new, *old], strict=True))
        problem_list(items, lambda p: self._go_to(listed[id(p)]), before=before)

    def _go_to(self, problem: EditorProblem) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            path = Path(problem.file)
            if path.parts[0] != self.folder and path.parts[0] == "fixtures":
                # the fixture editor shows the wire; what was said goes with it
                session.say_next(f"{problem.problem}. {problem.fix or ''}".strip())
                key = quote(wire_key(problem.field or ""))
                ui.navigate.to(f"/fixtures/{quote(path.stem)}/edit?select={key}")
                return
            if path.parts[0] != self.folder:
                fix = f" {problem.fix}" if problem.fix else ""
                self.frame.note.changed(f"In {problem.file}: {problem.problem}.{fix}", undo=False)
                return
            tab, key, _ = self.place(problem)
            if self.one_file and path.stem != self.id:
                ui.navigate.to(f"{self.url(path.stem)}?select={quote(key)}")
                return
            if tab != self.tab:
                self.tab = tab
                self.render()
            self.selected = ""
            self.pick(key)

    def _moved(self) -> list[Path]:
        """The files changed on disk since their unsaved changes were started."""
        moved = []
        for change in self.ws.preview():
            source = change.renamed_from if isinstance(change, FileSave) else None
            found = store.read_definition_bytes(source or change.path)
            now = None if found is None else store.version_of(found)
            if now != change.version or (source and change.path.exists()):
                moved.append(source or change.path)
        return moved

    def _conflict(self, reason: str = "") -> None:
        moved = self._moved()
        names = ", ".join(self._name_of(p) for p in moved)
        said = self.short(reason or f"{names} changed on disk after you started editing.")
        also = self._dropped_too(moved)
        went = f" Those to {also} go too: one change went into them together." if also else ""
        with ui.dialog().classes("tk-dialog") as dialog, ui.card().classes("tk-card"):
            with el("h2"):
                ui.label("Saving is refused")
            ui.label(
                f"{said} To go on, drop your unsaved changes to {names or 'it'} and read it "
                f"again, then make them once more.{went} Changes to other files are kept."
            ).classes("tk-path")
            with el("div", "tk-actions"):
                button("Keep editing", dialog.close)
                drop = "Drop its changes and read again"
                button(drop, lambda: self._discard(moved), primary=True)
        dialog.open()

    def _discard(self, paths: list[Path]) -> None:
        for path in paths:
            self.ws.drop(path)
        session.mark_unsaved(bool(self.ws.changed()))
        # a list page has no file of its own: its address is all there is of it
        found = self.ws.current_id(self.kind, self.id) if self.one_file else self.id
        ui.navigate.to(self.url(found or "") if found or not self.one_file else self.route)

    def _diffs(self) -> list[FileDiff]:
        """What a save would write, as the dialog shows it."""
        files = []
        hidden, sides = self.hidden(), self.ws.sides()
        for change in self.ws.preview():
            name = self.short(str(change.path))
            if isinstance(change, FileSave) and change.renamed_from:
                name = f"{self.short(str(change.renamed_from))} → {name}"
            diff = hidden.diff(change.path, *sides.get(change.path, ("", "")), change.diff)
            files.append(FileDiff(path=name, diff=diff))
        return files

    def save(self, typed: dict[str, str]) -> None:
        """``typed`` is the text of each field that shows what was typed into it."""
        if not self.opened or self._saving:
            return
        with self.frame.element:
            files = self._diffs()
            if unread := not_received(self.frame.element, typed):
                (name, text), *more = unread
                others = f" (and {len(more)} more)" if more else ""
                self.frame.note.refused(
                    f"Not saved: the server does not have “{text}”, which {name} shows{others}. "
                    "Type it again."
                )
            elif not files:
                self.frame.note.refused("Nothing changed, so there is nothing to save.")
            elif self._moved():
                self._conflict()
            elif any(not p.existed_before for p in self.problems):
                self._list_problems()
            else:
                self._ask_save(files)

    def _ask_save(self, files: list[FileDiff], *, changed: bool = False) -> None:
        """Show the changes, and the branch they go to when it is not where they were started."""
        moved = self._branch_moved()
        save_dialog(files, lambda: self._write(files, moved), changed=changed, moved=moved)

    def _block(self, saving: bool) -> None:
        """No field takes anything while a save runs."""
        self._saving = saving
        element = self.frame.element
        element.props(add="inert") if saving else element.props(remove="inert")

    async def _write(self, shown: list[FileDiff], to: tuple[str, str] | None) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if here := branch.label():
                await here.look()  # what the page shows can be two seconds old
            if self._saving:
                return
            files = self._diffs()
            # changed since the dialog opened, or another branch: show it and ask again
            if files != shown or self._branch_moved() != to:
                if files:
                    self._ask_save(files, changed=files != shown)
                else:
                    self.frame.note.refused("Nothing changed, so there is nothing to save.")
                return
            self._block(True)
            self.render_state()
            try:
                written = await run.io_bound(self.ws.save)
            except store.StaleVersionError as exc:
                self._conflict(f"{Path(str(exc.file)).name}: {exc.problem}.")
            except SaveBlockedError as exc:
                self.problems = self._masked(exc.problems)
                self._list_problems()
            except PartialSaveError as exc:
                self.frame.note.refused(self.short(exc.problem))
            except ConfigError as exc:
                file = Path(str(exc.file)).name if exc.file else ""
                said = f"{file}: {exc.problem}. {exc.fix or ''}".strip(": ")
                self.frame.note.refused(self.short(said))
            else:
                count = len(written or [])
                self.problems = [p for p in self.problems if p.existed_before]
                session.mark_unsaved(bool(self.ws.changed()))
                self._sync_branch()
                self.frame.note.changed(
                    f"Saved {count} file{'' if count == 1 else 's'}", undo=False
                )
                self.on_disk = self.disk_ids()
                self.read()
                if self.one_file:
                    self.frame.set_files(self.files(), self.id)
            finally:
                self._block(False)
            self.render()


async def open_page(page: EditorPage, *, created: bool = False) -> None:
    """The body of an editor's page function: build the page, then read the files.

    The page is built before the browser connects: its scripts only run when they come
    with it.
    """
    page.on_disk = page.disk_ids()
    page.build(sorted({*page.on_disk, page.id} - {""}))
    await ui.context.client.connected(timeout=_CONNECTS_WITHIN)
    page.ws = workspace = session.workspace(page.root)
    read = [str(path.resolve()) for path in workspace.reread()]
    fresh = not workspace.changed()
    if fresh:
        workspace.discard()  # nothing to keep: read the files as they are now
        branch.note_unsaved(False)
    elif page.one_file:
        found = workspace.current_id(page.kind, page.id)
        if found and found != page.id:  # renamed, not saved yet: go where it is now
            ui.navigate.to(page.url(found))
            return
    unsaved = {f.id for f in workspace.changed() if f.kind == page.kind and f.change != "deleted"}
    if page.one_file:
        page.frame.set_files(page.files(), page.id)
    broken = page.broken()
    if broken and page.one_file and repairable(workspace, page.kind, page.id):
        broken = []
    if page.one_file and page.id not in unsaved and (broken or page.id not in page.on_disk):
        page.cannot_open(broken)
    else:
        try:
            page.start(created=created)
            page.say_impossible()
        except ConfigError as exc:
            said = f"{exc.problem}. Correct the file, then reload this page."
            page.frame.note.refused(page.short(said))
    said, undo = session.said_before()
    if read:
        names = ", ".join(page.short(path) for path in read)
        said = f"{names} changed outside and {'was' if len(read) == 1 else 'were'} read again"
        undo = False
    if said:
        page.frame.note.changed(said, undo=undo)
    if fresh and await session.lost_changes():
        page.frame.note.refused(session.LOST)
