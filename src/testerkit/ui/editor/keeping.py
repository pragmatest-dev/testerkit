"""Drawing something anew while the browser keeps what stays the same.

NiceGUI drops an event for an element that is gone, and Vue makes the node of an element
with a new id anew: a click that was on its way, or a press that began before a redraw, is
lost. So a redrawn element takes over the id of the one it stands for, and the ids of its
event listeners. The browser then changes that node in place.

An element stands for an earlier one when both are of one kind, under matched parents, with
the same listeners and the same name: the ``aria-label``, else for one that takes events the
first text in it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from contextlib import contextmanager

from nicegui import ui
from pydantic import BaseModel, ConfigDict


class _Node(BaseModel):
    """What an element was before the redraw."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    element: ui.element
    key: tuple[str, ...]
    names: frozenset[str]
    """The names of the elements in it that take events."""
    listeners: list[int | str]
    """Their ids: text in NiceGUI 3, a number counted per browser tab from 4 on."""
    children: list[_Node]


@contextmanager
def keeping(container: ui.element, *, other_item: bool = False) -> Iterator[None]:
    """Keep what stays of ``container``'s elements over a redraw made in the block. Of
    ``other_item``, only the tabs stay: a press on any other control was meant for what was
    shown."""
    before = [_node(child) for child in _children(container)]
    yield
    _adopt(before, [_node(child) for child in _children(container)], other_item)


@contextmanager
def redrawn(container: ui.element) -> Iterator[None]:
    """Empty ``container`` and fill it in the block, keeping what stays of it."""
    with keeping(container), container:
        container.clear()
        yield


def _children(element: ui.element) -> list[ui.element]:
    return [child for slot in element.slots.values() for child in slot.children]


def _node(element: ui.element) -> _Node:
    children = [_node(child) for child in _children(element)]
    listeners: list[int | str] = list(element._event_listeners)
    types = [listener.type for listener in element._event_listeners.values()]
    name = str(element.props.get("aria-label") or element.props.get("data-keep") or "")
    if types and not name:
        name = _first_text(element)
    names = frozenset().union(*(child.names for child in children))
    if types:
        names |= {name}
    classes = element.classes[:1]
    key = (
        type(element).__name__,
        element.tag,
        *classes,
        str(element.props.get("role") or ""),
        str(element.props.get("data-col") or ""),
        name,
        *types,
    )
    return _Node(element=element, key=key, names=names, listeners=listeners, children=children)


def _first_text(element: ui.element) -> str:
    text = element._text or element.props.get("label")
    if text:
        return str(text)
    for child in _children(element):
        if found := _first_text(child):
            return found
    return ""


def _adopt(old: list[_Node], new: list[_Node], other_item: bool) -> None:
    pairs = sorted(
        (-len(a.names & b.names), at, earlier)
        for at, b in enumerate(new)
        for earlier, a in enumerate(old)
        if a.key == b.key
    )
    taken: set[int] = set()
    matched: dict[int, int] = {}
    for _, at, earlier in pairs:
        if at not in matched and earlier not in taken:
            matched[at] = earlier
            taken.add(earlier)
    for at, earlier in matched.items():
        was, now = old[earlier], new[at]
        if other_item and was.listeners and now.element.props.get("role") != "tab":
            continue
        _take_over(was, now.element)
        _adopt(was.children, now.children, other_item)


def _take_over(was: _Node, element: ui.element) -> None:
    """Give ``element`` the ids of the element it stands for."""
    old, client = was.element, element.client
    drawn, html_id = element.id, element.html_id
    element.id, old.id = old.id, drawn  # what still holds the old one writes to nothing
    client.elements.pop(drawn, None)
    client.outbox.updates.pop(drawn, None)
    client.elements[element.id] = element
    listeners = {}
    for listener_id, drawn_listener in zip(was.listeners, element._event_listeners.values()):
        # A copy: from NiceGUI 4 on, a listener keeps what it once sent to the browser.
        listener = dataclasses.replace(drawn_listener, element_id=element.id)
        listener.id = listener_id  # type: ignore[assignment]
        listeners[listener_id] = listener
    element._event_listeners = listeners
    for name, value in list(element.props.items()):
        if value == html_id:
            element.props[name] = element.html_id
    if isinstance(element, ui.input | ui.textarea) and isinstance(old, ui.input | ui.textarea):
        _keep_text(old, element)
    element.update()


def _keep_text(old: ui.input | ui.textarea, element: ui.input | ui.textarea) -> None:
    """The browser keeps the field: give it the text of the new one, or keep what was typed
    and not yet taken when the new one holds what the old one did."""
    shown = getattr(old, "tk_reported", None)
    typed = old.value
    if shown is not None and typed != shown and getattr(element, "tk_reported", None) == shown:
        element._send_update_on_value_change = False
        element.value = typed
        element._send_update_on_value_change = True
    elif typed != element.value:
        element.run_method("updateValue")
