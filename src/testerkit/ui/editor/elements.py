"""Plain elements and small updates that every editor page uses."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui


def el(tag: str, classes: str = "", text: str | None = None) -> ui.element:
    element = ui.element(tag).classes(classes)
    if text is not None:
        with element:
            ui.label(text).classes("inline")
    return element


def hit(classes: str, on_click: Callable[[], Any]) -> ui.element:
    """A bare button of the stylesheet's own look: a whole row, tile or add line."""
    element = ui.element("button").classes(classes)
    element.props["type"] = "button"
    element.on("click", lambda _: on_click())
    return element


def fold_line(
    title: str,
    note: str,
    folded: bool,
    on_click: Callable[[], Any],
    add: Callable[[], Any] | None = None,
) -> None:
    """The heading of a part of a list, which shows or hides it; with ``add``, an Add button
    at its end."""
    with el("div", "tk-sec"):
        with hit("tk-fold", on_click) as line:
            ui.label("▸" if folded else "▾")
            el("b", "", title)
            el("span", "tk-mute tk-one", note)
        if add is not None:
            with hit("tk-secadd", add) as more:
                ui.label("+ Add")
            more.props["aria-label"] = f"Add to {title}"
    line.props["aria-expanded"] = "false" if folded else "true"


def segments(text: str) -> list[tuple[str, bool]]:
    """A message cut at its backticks: each part, and whether it was between two."""
    parts = text.split("`")
    if len(parts) % 2 == 0:  # a mark without its other one is a character
        return [(text, False)]
    return [(part, at % 2 == 1) for at, part in enumerate(parts) if part]


def unmarked(text: str) -> str:
    """A message without its backticks, for where nothing can be styled."""
    return "".join(part for part, _ in segments(text))


def said(text: str, classes: str = "") -> ui.element:
    """A message, each word in backticks in the mono style without the marks."""
    parts = segments(text)
    if len(parts) == 1 and not parts[0][1]:
        return ui.label(parts[0][0]).classes(classes)
    with ui.element("div").classes(classes) as element:
        for part, marked in parts:
            ui.label(part).classes("inline whitespace-pre-wrap" + (" tk-mono" if marked else ""))
    return element


def why(text: str) -> ui.element:
    """A line of explanation."""
    return said(text, "tk-why")


def used_by(found: list[str], none: str, heading: str = "") -> None:
    """The places that use an item, or what to say when none does."""
    if heading:
        ui.label(heading).classes("tk-h3")
    if not found:
        why(none)
        return
    with el("ul", "tk-ul"):
        for text in found:
            with el("li"):
                ui.label(text)


def set_choice(select: ui.select, value: str) -> None:
    """Show ``value``, also one the list does not have."""
    if select.value != value:
        if value not in select.options:
            select.options = {value: value} | dict(select.options)
            select.update()
        select.value = value


def set_content(element: ui.html, content: str) -> None:
    element.content = content
