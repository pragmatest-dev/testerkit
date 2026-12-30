"""What the pages that show saved settings draw alike: a run's Configuration tab and the
Versions tab of a definition. Names and values are drawn as text elements, never as HTML.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from itertools import groupby

from nicegui import ui

from testerkit.config_versions import Setting, SettingChange
from testerkit.ui.editor.elements import el
from testerkit.ui.shared.components import render_no_data_card

# An old value longer than this keeps its end when it is cut to fit its line.
_TAIL = 9


# A sheet over a narrow page hides what is under it: scroll the picked line above it.
PICKED_ABOVE_SHEET = """
requestAnimationFrame(() => {
  if (window.innerWidth > 820) return;
  const row = document.querySelector(".tk-config .tk-list .tk-on");
  const sheet = document.querySelector(".tk-config.tk-open .tk-panel");
  if (!row || !sheet) return;
  const hidden = row.getBoundingClientRect().bottom - sheet.getBoundingClientRect().top;
  if (hidden > 0) row.closest(".q-page")?.scrollBy(0, hidden + 8) ?? window.scrollBy(0, hidden + 8);
});
"""


HIDDEN_VALUE = "A hidden value (password or token) can't be compared"


def counted(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def load_failed(container: ui.element, title: str, again: Callable[[], Awaitable[object]]) -> None:
    """In *container*, that something could not be loaded, and a button that tries *again*."""
    with container:
        render_no_data_card(
            ui.column().classes("w-full"), title=title, reason="The server's log has the error."
        )
        ui.button("Try again", on_click=again).classes("testerkit-button").props("flat")


def text(value: str, classes: str = "") -> ui.label:
    return ui.label(value).classes(f"inline {classes}".strip())


def words(value: str) -> None:
    """*value* that may wrap between words, and after ``.`` ``:`` ``/`` when it must."""
    for piece in filter(None, re.split(r"(?<=[./])|(?<=:)(?!:)", value)):
        el("span", "", piece)
        ui.element("wbr")


def first_change(change: SettingChange) -> None:
    """One change on one line of a row. The old value is what gives way."""
    el("span", "tk-cfg-key", change.label)
    if change.kind != "changed":
        el("span", "tk-cfg-new tk-cfg-b", change.kind)
        return
    old = change.committed or ""
    cut = len(old) - _TAIL if len(old) > 2 * _TAIL else len(old)
    with el("span", "tk-cfg-old tk-cfg-cut" if old[cut:] else "tk-cfg-old"):
        el("span", "tk-cfg-head", old[:cut])
        if old[cut:]:
            el("span", "tk-cfg-tail", old[cut:])
    el("span", "tk-cfg-arrow", "→")
    el("span", "tk-cfg-new tk-cfg-b", change.run or "")


def facts(named: list[tuple[str, Callable[[], None]]]) -> None:
    with el("dl", "tk-cfg-src"):
        for name, draw in named:
            el("dt", "", name)
            with el("dd"):
                draw()


def changes_table(changes: list[SettingChange], before: str, after: str) -> None:
    """Each entry's changes: the setting on its own line, the two values under it, under the
    headings *before* and *after*."""
    with el("div", "tk-cfg-set"):
        if any(change.kind == "changed" for change in changes):
            with el("div", "tk-cfg-pair tk-cfg-th"):
                el("span", "", before)
                el("span", "", after)
        for entry, of_entry in groupby(changes, key=lambda change: change.entry):
            if entry:
                el("div", "tk-cfg-group", entry)
            for change in of_entry:
                with el("div", "tk-cfg-one"):
                    if change.kind != "changed":
                        words(change.key or change.entry)
                        text(" ")
                        text(change.kind, "tk-cfg-b")
                        continue
                    with el("div", "tk-cfg-name"):
                        words(change.key)
                    with el("div", "tk-cfg-pair"):
                        with el("div"):
                            words(change.committed or "")
                        with el("div"), el("mark"):
                            words(change.run or "")


def settings_list(settings: list[Setting]) -> None:
    """Settings by entry, one line each; those of no entry first, so none reads as part of one."""
    with el("div", "tk-cfg-set"):
        ordered = sorted(settings, key=lambda setting: bool(setting.entry))
        for entry, of_entry in groupby(ordered, key=lambda setting: setting.entry):
            if entry:
                el("div", "tk-cfg-group", entry)
            for setting in of_entry:
                with el("div", "tk-cfg-kv"):
                    with el("span", "tk-mute"):
                        words(setting.key)
                    with el("span"):
                        words(setting.value)
