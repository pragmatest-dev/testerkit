"""The page every config editor sits in: top bar, tabs, list, side panel and change note.

On a narrow page the app's navigation folds away behind a button. On a phone the side panel
also lies over the list, just under the picked row (the list's element with the class
``tk-on``).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from nicegui import ui
from pydantic import BaseModel, ConfigDict

from testerkit.ui.editor.controls import button, text_field
from testerkit.ui.editor.elements import said
from testerkit.ui.editor.fit import FIT_SCRIPT
from testerkit.ui.editor.icons import icon_svg
from testerkit.ui.editor.keep import KEEP_SCRIPT, TAB_KEYS_SCRIPT
from testerkit.ui.editor.keeping import redrawn
from testerkit.ui.editor.offers import OFFERS_SCRIPT
from testerkit.ui.shared.layout import create_layout

# this wide and narrower, a phone; editor.css says the same
_PHONE = 820

_STYLESHEET = Path(__file__).parent.parent / "static" / "editor" / "editor.css"

# Ctrl+Z and Ctrl+Shift+Z undo and redo the editor's changes, in a field too: the field
# is left first, so what was typed is one of those changes. Behind an open dialog they do
# nothing.
_UNDO_KEYS = """<script>
document.addEventListener("keydown", (event) => {
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "z") return;
  event.preventDefault();
  if (document.querySelector(".q-dialog")) return;
  document.activeElement?.blur?.();
  emitEvent("tk_undo_key", event.shiftKey);
});
</script>"""

# Save brings each text typed into a field that still shows it, so that one the server never
# got holds the save up. A field that only the server wrote is not looked at: what it shows
# may be a moment behind.
_TYPED = """<script>
document.addEventListener("input", (event) => {
  if (event.isTrusted) event.target.tkTyped = event.target.value;
}, true);
</script>"""
_SAVE_CLICK = """() => {
  const typed = {};
  for (const el of document.querySelectorAll(".tk-frame input[id], .tk-frame textarea[id]")) {
    if (el.tkTyped === el.value) typed[el.id] = el.value;
  }
  emit(typed);
}"""

# the open tab may be past the edge of a narrow screen
_SHOW_TAB = """
requestAnimationFrame(() =>
  document.querySelector(".tk-tabs [aria-selected=true]")
    ?.scrollIntoView({block: "nearest", inline: "nearest"}));
"""

_SHOW_PICKED = f"""
requestAnimationFrame(() => {{
  if (window.innerWidth > {_PHONE}) return;
  const list = document.querySelector(".tk-list");
  const row = list?.querySelector(".tk-on");
  // a wiring keeps its place while the picked line shows above the sheet
  const sheet = document.querySelector(".tk-wiring .tk-panel");
  if (!row) return;
  const top = list.getBoundingClientRect().top;
  if (!sheet) {{ list.scrollTop += row.getBoundingClientRect().top - top; return; }}
  // both ends of the picked wire, scrolled only as far as it takes; the pin when not both fit
  const boxes = [...list.querySelectorAll(".tk-on")].filter((e) => e.offsetParent)
    .map((e) => e.getBoundingClientRect());
  if (!boxes.length) return;
  const first = Math.min(...boxes.map((b) => b.top));
  const hidden = Math.max(...boxes.map((b) => b.bottom)) - sheet.getBoundingClientRect().top;
  if (first < top) list.scrollTop += first - top;
  else if (hidden > 0) list.scrollTop += Math.min(hidden + 8, first - top);
}});
"""


class Tab(BaseModel):
    """One tab over the list, with the number of items in it."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    count: int | None = None
    mark: str = ""
    """A word after the count, such as ``default``."""
    lead: str = ""
    """A word before this tab, for the group it starts."""
    action: bool = False
    """It does something and is never the open one."""
    end: bool = False
    """It stands at the right end of the row."""


class PanelTab(BaseModel):
    """One tab of the side panel. A ``scrolls`` tab (the YAML) does not set the height."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    scrolls: bool = False


def _icon_button(icon: str, label: str, on_click: Callable[..., Any], *classes: str) -> ui.button:
    return button(icon=icon, label=label, on_click=on_click, ghost=True).classes(" ".join(classes))


class SidePanel:
    """The panel of the picked item. Always there on a wide page; opened over the list on a phone.

    Call ``show`` when another item is picked. It builds the panel anew, so to keep the
    panel up to date while someone types, set the fields' values instead.
    """

    def __init__(self, frame: ui.element) -> None:
        self._frame = frame
        self.element = ui.element("aside").classes("tk-panel")
        self.element.on("keydown.escape", self.close)
        self.actions: ui.element | None = None
        self.active = ""
        self.is_open = False
        self._tabs: dict[str, ui.element] = {}
        self._bodies: dict[str, ui.element] = {}

    def show(
        self,
        title: str,
        tabs: Sequence[PanelTab],
        *,
        icon: str | None = None,
        sub: str = "",
        on_rename: Callable[[str], Any] | None = None,
        name_label: str = "Name",
    ) -> dict[str, ui.element]:
        """Set the panel's title and tabs, and return the container of each tab to fill.

        The open tab stays open when the new item has it too. ``self.actions`` then takes
        the item's buttons.
        """
        if self.active not in [t.key for t in tabs]:
            self.active = tabs[0].key
        self._tabs, self._bodies = {}, {}
        self.element.clear()
        with self.element:
            with ui.element("div").classes("tk-panel-hd"):
                with ui.element("div").classes("tk-panel-ttl"):
                    if icon is not None:
                        ui.html(icon_svg(icon, 18), sanitize=False, tag="span")
                    if on_rename is None:
                        ui.label(title).classes("tk-tn-text")
                    else:
                        name = text_field(name_label, title, on_rename, cell=True)
                        name.element.classes("tk-tn", remove="tk-cell")
                    self.actions = ui.element("div").classes("tk-panel-actions")
                    _icon_button("x", "Close", self.close, "tk-sm", "tk-phone")
                if sub:
                    ui.label(sub).classes("tk-panel-sub tk-mute tk-one")
                strip = ui.element("div").classes("tk-ptabs")
                strip.props["role"] = "tablist"
                with strip:
                    for tab in tabs:
                        element = ui.element("button").classes("tk-ptab")
                        element.props["type"] = "button"
                        element.props["role"] = "tab"
                        element.on("click", lambda _, key=tab.key: self.select(key))
                        element.mark(f"tab {tab.key}")
                        with element:
                            ui.label(tab.label)
                        self._tabs[tab.key] = element
            with ui.element("div").classes("tk-bodies"):
                for tab in tabs:
                    body = ui.element("div").classes("tk-body")
                    body.props["role"] = "tabpanel"
                    body.props["aria-label"] = tab.label
                    if tab.scrolls:
                        body.classes("tk-scroll")
                    self._bodies[tab.key] = body
        self.select(self.active)
        return self._bodies

    def select(self, key: str) -> None:
        """Open one tab. Nothing is built or removed, so nothing moves."""
        self.active = key
        for other, element in self._tabs.items():
            element.props["aria-selected"] = "true" if other == key else "false"
            element.update()
        for other, body in self._bodies.items():
            body.classes(add="tk-on") if other == key else body.classes(remove="tk-on")

    def open(self) -> None:
        """On a phone: lay the panel over the list, with the picked row above it."""
        self.is_open = True
        self._frame.classes(add="tk-open")
        ui.run_javascript(_SHOW_PICKED)

    def close(self) -> None:
        self.is_open = False
        self._frame.classes(remove="tk-open")


class ChangeNote:
    """The line under the list: a hint, or what the last change did and its Undo."""

    def __init__(
        self,
        hint: str,
        phone_hint: str,
        on_undo: Callable[[], Any],
        on_new: Callable[[], Any] | None,
    ) -> None:
        self._hint, self._phone_hint = hint, phone_hint
        self._on_undo, self._on_new = on_undo, on_new
        self._on_phone: Callable[[], Any] | None = None
        self.offers_new = on_new is not None
        self._new_link: ui.element | None = None
        self.element = ui.element("div").classes("tk-note")
        self.element.props["role"] = "status"
        self.clear()

    def set_hint(
        self,
        hint: str,
        phone_hint: str,
        on_phone: Callable[[], Any] | None = None,
        *,
        listed: bool = False,
    ) -> None:
        """Another hint. With ``on_phone``, the phone's is a button. With ``listed``, that
        button opens what the column lists, so it also shows wherever there is no column."""
        self._hint, self._phone_hint, self._on_phone = hint, phone_hint, on_phone
        self.element.classes(add="tk-has-list") if listed else self.element.classes(
            remove="tk-has-list"
        )
        self.clear()

    def clear(self) -> None:
        """Back to the hint."""
        self.element.classes(remove="tk-no")
        with redrawn(self.element):
            ui.label(self._hint).classes("tk-note-text tk-faint tk-desk")
            with ui.element("div").classes("tk-note-text tk-faint tk-phone-hint"):
                if self._on_phone is not None:
                    bar = ui.element("button").classes("tk-link")
                    bar.props["type"] = "button"
                    bar.on("click", lambda _: self._on_phone() if self._on_phone else None)
                    with bar:
                        ui.label(self._phone_hint)
                else:
                    ui.label(self._phone_hint).classes("inline")
                if self._on_new is not None and self._on_phone is None:
                    link = ui.element("button").classes("tk-link ml-1")
                    link.props["type"] = "button"
                    link.on("click", lambda _: self._on_new() if self._on_new else None)
                    with link:
                        ui.label("New")
                    link.set_visibility(self.offers_new)
                    self._new_link = link

    def offer_new(self, offered: bool) -> None:
        """Show or hide the hint's **New**, on a page that has one."""
        self.offers_new = offered
        if self._new_link is not None and not self._new_link.is_deleted:
            self._new_link.set_visibility(offered)

    def changed(self, text: str, *, undo: bool = True) -> None:
        """Say what was changed."""
        self.element.classes(remove="tk-no")
        with redrawn(self.element):
            with ui.element("div").classes("tk-note-text"):
                with ui.element("b"):
                    said(text)
            if undo:
                link = ui.element("button").classes("tk-link")
                link.props["type"] = "button"
                link.on("click", lambda _: self._on_undo())
                with link:
                    ui.label("Undo")

    def refused(self, reason: str) -> None:
        """Say why nothing was changed."""
        self._warn("Not done.", reason)

    def to_repair(self, reason: str) -> None:
        """Say what the file holds that has to be changed."""
        self._warn("To repair.", reason)

    def _warn(self, heading: str, reason: str) -> None:
        self.element.classes(add="tk-no")
        with redrawn(self.element):
            with ui.element("div").classes("tk-note-text"):
                with ui.element("b").classes("tk-warn mr-1"):
                    ui.label(heading).classes("inline")
                said(reason, "inline")


class EditorFrame:
    """A whole editor page. Build it first in the page function; it makes the app's layout.

    Fill ``list`` with rows and ``panel`` with the picked item. The top bar shows only the
    buttons that have a callback. A page has either ``files`` to pick from or a ``title``.
    """

    def __init__(
        self,
        *,
        on_undo: Callable[[], Any],
        on_redo: Callable[[], Any],
        on_save: Callable[[dict[str, str]], Any],
        hint: str,
        phone_hint: str,
        files: Sequence[str] | None = None,
        file: str = "",
        kind: str = "",
        title: str = "",
        description: str = "",
        on_file: Callable[[str], Any] | None = None,
        on_settings: Callable[[], Any] | None = None,
        on_new: Callable[[], Any] | None = None,
        on_problems: Callable[[], Any] | None = None,
        tabs: Sequence[Tab] = (),
        tab: str = "",
        on_tab: Callable[[str], Any] | None = None,
        tabs_note: str = "",
        column: bool = False,
    ) -> None:
        version = int(_STYLESHEET.stat().st_mtime)
        ui.add_head_html(f'<link rel="stylesheet" href="/static/editor/editor.css?v={version}">')
        ui.add_body_html(_UNDO_KEYS)
        ui.add_body_html(_TYPED)
        ui.add_body_html(KEEP_SCRIPT)
        ui.add_body_html(TAB_KEYS_SCRIPT)
        ui.add_body_html(OFFERS_SCRIPT)
        ui.add_body_html(FIT_SCRIPT)
        create_layout(title or "TesterKit")
        ui.query("body").classes("tk-editor", remove="bg-slate-50")
        ui.on("tk_undo_key", lambda e: on_redo() if e.args else on_undo())
        self._on_file, self._on_tab = on_file, on_tab
        self.tab = tab or (tabs[0].key if tabs else "")

        self.element = ui.element("div").classes("tk-frame")
        with self.element:
            with ui.element("div").classes("tk-top"):
                self.file: ui.select | None = None
                if files is not None:
                    # the kind of file, before the picker; on a phone inside its box
                    with ui.element("div").classes("tk-filebox"):
                        with ui.element("h1").classes("tk-title tk-kind"):
                            ui.label(kind)
                        self.file = ui.select(
                            list(files), value=file, on_change=lambda e: self._pick_file(e.value)
                        )
                        self.file.props(
                            "borderless dense hide-bottom-space options-dense "
                            "popup-content-class=tk-menu"
                        ).classes("tk-inp tk-file")
                        self.file.props["aria-label"] = f"{kind} file"
                else:
                    with ui.element("h1").classes("tk-title"):
                        ui.label(title)
                if on_settings is not None:
                    button("Settings", on_settings).classes("tk-desk")
                    _icon_button("settings", "Settings", on_settings, "tk-phone")
                self._description = ui.label(description).classes("tk-desc tk-mute tk-one tk-desk")
                ui.element("span").classes("tk-sp")
                self._new = button("New", on_new).classes("tk-desk") if on_new else None
                self._undo = _icon_button("undo", "Undo", on_undo, "tk-undo")
                self._redo = _icon_button("redo", "Redo", on_redo, "tk-desk")
                self._left = button("", on_problems).classes("tk-warnbtn tk-left")
                with self._left:
                    self._left_count = ui.label("")
                    ui.label("left").classes("tk-left-word")
                self._left.set_visibility(False)
                self._save = button("Save", primary=True)
                self._save.on(
                    "click",
                    lambda e: on_save(e.args if isinstance(e.args, dict) else {}),
                    js_handler=_SAVE_CLICK,
                )
            self._tab_bar = ui.element("div").classes("tk-tabs")
            self._tab_bar.props["role"] = "tablist"
            self.column: ui.element | None = None
            """The column left of the list, for what can be added; wide pages only."""
            if column:
                self.element.classes("tk-has-column")
                self.column = ui.element("div").classes("tk-column")
            self.list = ui.element("div").classes("tk-list")
            backdrop = ui.element("button").classes("tk-backdrop")
            backdrop.props["type"] = "button"
            backdrop.props["aria-label"] = "Close settings"
            backdrop.props["tabindex"] = "-1"
            self.panel = SidePanel(self.element)
            backdrop.on("click", lambda _: self.panel.close())
            with ui.element("div").classes("tk-foot"):
                self.moved = ui.element("div").classes("tk-moved")
                """A line for each file that changed on disk under unsaved changes."""
                self.moved.props["role"] = "status"
                self.note = ChangeNote(hint, phone_hint, on_undo, on_new)
        self.list.on("keydown.escape", self.panel.close)
        self.set_tabs(tabs, self.tab, note=tabs_note)
        self.set_state(can_undo=False, can_redo=False, can_save=False, save_hint="Nothing changed")

    def _pick_file(self, value: str) -> None:
        if self._on_file is not None:
            self._on_file(value)

    def _pick_tab(self, key: str) -> None:
        if key == self.tab:
            return
        self.tab = key
        for other, element in self._tab_buttons.items():
            element.props["aria-selected"] = "true" if other == key else "false"
            element.update()
        self.panel.close()
        if self._on_tab is not None:
            self._on_tab(key)

    def set_tabs(self, tabs: Sequence[Tab], active: str = "", *, note: str = "") -> None:
        """Redraw the tabs, with ``active`` as the open one. ``note`` follows the last tab."""
        self.tab = active or self.tab
        self._tab_buttons: dict[str, ui.element] = {}
        with redrawn(self._tab_bar):
            for tab in tabs:
                if tab.lead:
                    ui.label(tab.lead).classes("tk-tabs-note tk-mute tk-desk")
                element = ui.element("button").classes("tk-tab")
                element.props["type"] = "button"
                if tab.action:
                    element.classes("tk-tabadd")
                else:
                    element.props["role"] = "tab"
                    element.props["aria-selected"] = "true" if tab.key == self.tab else "false"
                if tab.end:
                    element.classes("tk-tabend")
                element.on("click", lambda _, key=tab.key: self._pick_tab(key))
                with element:
                    ui.label(tab.label).classes("inline")
                    if tab.count:
                        with ui.element("i"):
                            ui.label(str(tab.count))
                    if tab.mark:
                        ui.label(tab.mark).classes("tk-tab-mark")
                self._tab_buttons[tab.key] = element
            if note:
                ui.label(note).classes("tk-tabs-note tk-mute tk-one")
        ui.run_javascript(_SHOW_TAB)

    @property
    def offers_new(self) -> bool:
        return self._new is not None and self._new.visible

    def offer_new(self, offered: bool) -> None:
        """Show or hide **New**, on a page that has it."""
        if self._new is not None:
            self._new.set_visibility(offered)
            self.note.offer_new(offered)

    def set_files(self, files: Sequence[str], file: str) -> None:
        """Change the files offered and the one picked."""
        if self.file is not None:
            self.file.set_options(list(files), value=file)

    def set_description(self, text: str) -> None:
        self._description.text = text

    def set_state(
        self,
        *,
        can_undo: bool,
        can_redo: bool,
        can_save: bool,
        save_hint: str = "",
        left: int = 0,
    ) -> None:
        """Enable the buttons. Save only looks off when it cannot save: it still calls
        ``on_save``, which says why. ``left`` is the number of things still needed, and
        ``save_hint`` says why Save is off."""
        self._undo.set_enabled(can_undo)
        self._redo.set_enabled(can_redo)
        # Not disabled: a click while a typed value is still on its way must not be lost.
        self._save.classes(remove="tk-off") if can_save else self._save.classes(add="tk-off")
        self._save.props["aria-disabled"] = "false" if can_save else "true"
        self._save.props["tabindex"] = "0" if can_save else "-1"
        self._save.props["title"] = "" if can_save else save_hint
        self._save.update()
        self._left_count.text = str(left)
        self._left.props["aria-label"] = f"{left} left"
        self._left.update()
        self._left.set_visibility(left > 0)
