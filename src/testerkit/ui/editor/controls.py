"""Buttons, chips and fields.

A field reports what was typed when it is left or Enter is pressed, not on every key.
Setting a field to the value it already reported does nothing, so a page that updates
while someone types keeps their text and caret.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext
from typing import Any

from nicegui import ui

from testerkit.execution.redaction import hide_userinfo
from testerkit.ui.editor.hidden import Hidden
from testerkit.ui.editor.icons import icon_svg
from testerkit.ui.editor.offers import offering


def button(
    text: str = "",
    on_click: Callable[..., Any] | None = None,
    *,
    icon: str | None = None,
    label: str | None = None,
    primary: bool = False,
    ghost: bool = False,
    small: bool = False,
) -> ui.button:
    """A button. One with only an icon needs ``label``, its name for screen readers."""
    element = ui.button(text, on_click=on_click, color=None).props("flat no-caps")
    element.classes("tk-btn")
    for name, on in (("tk-pri", primary), ("tk-ghost", ghost), ("tk-sm", small)):
        if on:
            element.classes(name)
    if icon is not None:
        if not text:
            element.classes("tk-ico")
        with element:
            ui.html(icon_svg(icon), sanitize=False, tag="span")
    if label is not None:
        element.props["aria-label"] = label
        element.update()
    return element


def chip(text: str, tone: str = "") -> ui.label:
    """A small tag. ``tone`` is "", "act", "pass", "warn" or "fail"."""
    element = ui.label(text).classes("tk-chip")
    if tone:
        element.classes(f"tk-{tone}")
    return element


def number_text(value: float | None) -> str:
    """A number as a field shows it: every digit the value has, no trailing ``.0``."""
    if value is None:
        return ""
    return repr(float(value)).removesuffix(".0")


class Field:
    """One input. ``element`` is the NiceGUI input."""

    def __init__(
        self,
        element: ui.input,
        text: str,
        commit: Callable[[str], bool],
        needed: bool,
        label: ui.label | None = None,
        *,
        enter: bool = True,
    ) -> None:
        self.element = element
        self._label = label
        self._report(text)
        self._commit = commit
        self._committing = False
        self.set_needed(needed)
        # "focusout", not "blur": Quasar reports a blur late, after what follows it
        element.on("focusout", self._leave)
        if enter:  # in a field of several lines Enter starts a new one
            element.on("keydown.enter", self._leave)

    def set_value(self, value: str | float | None) -> None:
        """Show ``value``, unless it is the one the field already holds."""
        text = value if isinstance(value, str) else number_text(value)
        if text == self._reported:
            return
        if not self._committing:  # written over from elsewhere: what was typed is history
            _received(self.element).pop(self.element.html_id, None)
        first = not self._reported and not self.element.value
        self._report(text)
        if not first:
            self.element.value = text
            return
        # A first fill needs no ``updateValue`` call to the browser. That call arrives after
        # the field is drawn and would undo text ``keep.py`` has just put back into it.
        self.element._send_update_on_value_change = False
        self.element.value = text
        self.element._send_update_on_value_change = True
        self.element.update()

    def _report(self, text: str) -> None:
        self._reported = text
        self.element.tk_reported = text  # type: ignore[attr-defined]  # for keeping.py

    def set_label(self, text: str) -> None:
        """Change what the field is called."""
        if self._label is not None and self._label.text != text:
            self._label.text = text
            self.element.props["aria-label"] = text
            self.element.update()

    def take(self, text: str) -> None:
        """Put ``text`` in the field and report it, as when it was typed."""
        self.element.value = text
        self._leave()

    def set_placeholder(self, text: str) -> None:
        """Change what the empty field says."""
        if self.element.props.get("placeholder") != text:
            self.element.props["placeholder"] = text
            self.element.update()

    def set_needed(self, needed: bool) -> None:
        """Mark the field as missing something a save needs."""
        self.element.classes(add="tk-need") if needed else self.element.classes(remove="tk-need")

    def _leave(self) -> None:
        text = self.element.value or ""
        _seen(self.element, text)
        _received(self.element)[self.element.html_id] = text
        if text == self._reported:
            return
        before = self._reported
        self._report(text)
        self._committing = True
        try:
            taken = self._commit(text)
        finally:
            self._committing = False
        if not taken and not self.element.is_deleted:
            self._report(before)
            self.element.value = before


def _frame(element: ui.element) -> ui.element | None:
    return next((e for e in element.ancestors() if "tk-frame" in e.classes), None)


def _received(element: ui.element) -> dict[str, str]:
    """By field, the text the server last got from the browser, while nothing wrote over it."""
    frame = _frame(element)
    if frame is None:
        return {}
    if not hasattr(frame, "tk_received"):
        frame.tk_received = {}  # type: ignore[attr-defined]
    return frame.tk_received  # type: ignore[attr-defined]


def not_received(frame: ui.element, typed: Mapping[str, str]) -> list[tuple[str, str]]:
    """The fields whose typed text, ``typed`` by element, the server does not have: each with
    its name and that text."""

    def line(text: str) -> str:  # a one-line input drops line ends
        return text.replace("\r", "").replace("\n", "")

    received = getattr(frame, "tk_received", {})
    found = []
    for element in frame.descendants():
        reported = getattr(element, "tk_reported", None)
        text = typed.get(element.html_id)
        if reported is None or text is None:
            continue
        has = {line(reported), line(received.get(element.html_id, reported))}
        if line(text) not in has:
            found.append((str(element.props.get("aria-label")), text))
    return found


def _seen(element: ui.element, text: str) -> None:
    """Tell the browser the server has this field's text: ``keep.py`` puts back what it does
    not have when the field is redrawn. A text that holds a password is not sent back."""
    frame = _frame(element)
    if frame is None:
        return
    if "data-wide" in frame.props:
        shown = hide_userinfo(text, address="data-address" in element.props)
    else:
        shown = Hidden().text(text, wide=False)
    if shown != text:
        return
    seen = json.loads(frame.props.get("data-seen") or "{}")
    seen.pop(element.html_id, None)
    seen[element.html_id] = text
    frame.props["data-seen"] = json.dumps(dict(list(seen.items())[-100:]))
    frame.update()


def _field(
    label: str,
    text: str,
    commit: Callable[[str], bool],
    *,
    placeholder: str,
    needed: bool,
    cell: bool,
    right: bool,
    bare: bool = False,
    lines: bool = False,
) -> Field:
    """An input, under its label unless it is a ``cell`` of a list or ``bare``; with ``lines``
    it takes several lines."""
    shown = None
    kind = ui.textarea if lines else ui.input
    if cell or bare:
        element = kind(value=text)
    else:
        with ui.element("div").classes("tk-f"):
            shown = ui.label(label).classes("tk-lb")
            element = kind(value=text)
    element.props("borderless dense hide-bottom-space").classes("tk-inp")
    if lines:
        element.props("autogrow")
        element.classes("tk-lines")
    element.props["aria-label"] = label
    element.props["spellcheck"] = "false"
    element.props["autocomplete"] = "off"
    element.props["placeholder"] = placeholder or ("needed" if needed else "")
    if cell:
        element.classes("tk-cell")
    if right:
        element.classes("tk-right")
    return Field(element, text, commit, needed, shown, enter=not lines)


def text_field(
    label: str,
    value: str,
    on_change: Callable[[str], Any],
    *,
    placeholder: str = "",
    needed: bool = False,
    cell: bool = False,
    bare: bool = False,
    suggest: Sequence[str] = (),
    offers: Sequence[tuple[str, str]] = (),
    lines: bool = False,
) -> Field:
    """A field for text. ``on_change`` returns ``False`` to refuse what was typed, which puts
    the old text back. A ``bare`` field has no label above it; ``suggest`` are words the
    field completes while typing, ``offers`` a list it shows while it has the focus (see
    :mod:`~testerkit.ui.editor.offers`). With ``lines`` the field takes several lines, for a text
    that has them."""

    def commit(text: str) -> bool:
        return on_change(text) is not False

    box = ui.element("div").classes("tk-offering") if offers else None
    with box or nullcontext():
        field = _field(
            label,
            value,
            commit,
            placeholder=placeholder,
            needed=needed,
            cell=cell,
            right=False,
            bare=bare,
            lines=lines,
        )
    if box is not None:
        offering(field, box, offers)
    if suggest:  # a list to pick from on a phone, a completion with Tab elsewhere
        field.element.set_autocomplete(list(suggest))
    return field


def number_field(
    label: str,
    value: float | None,
    on_change: Callable[[float | None], Any],
    on_refused: Callable[[str], Any],
    *,
    placeholder: str = "",
    needed: bool = False,
    cell: bool = False,
    bare: bool = False,
) -> Field:
    """A field for a number; empty is ``None``. Text that is not a number is taken back out,
    and ``on_refused`` gets the reason."""

    def commit(text: str) -> bool:
        number: float | None = None
        if text.strip():
            try:
                number = float(text)
            except ValueError:
                number = math.nan
            if not math.isfinite(number):
                on_refused(f"“{text}” is not a number.")
                return False
        on_change(number)
        return True

    field = _field(
        label,
        number_text(value),
        commit,
        placeholder=placeholder,
        needed=needed,
        cell=cell,
        right=cell,
        bare=bare,
    )
    field.element.props["inputmode"] = "decimal"
    return field


def choice(
    label: str,
    value: str,
    options: Mapping[str, str] | Sequence[str],
    on_change: Callable[[str], Any],
    *,
    needed: bool = False,
    cell: bool = False,
    bare: bool = False,
) -> ui.select:
    """A dropdown. A value the list does not hold is kept and listed first. A ``bare`` one
    has no label above it."""
    listed = dict(options) if isinstance(options, Mapping) else {o: o for o in options}
    if value not in listed:
        listed = {value: value, **listed}

    def build() -> ui.select:
        element = ui.select(listed, value=value, on_change=lambda e: on_change(e.value))
        element.props(
            "borderless dense hide-bottom-space options-dense popup-content-class=tk-menu"
        )
        element.classes("tk-inp")
        element.props["aria-label"] = label
        if cell:
            element.classes("tk-cell")
        if needed:
            element.classes("tk-need")
        return element

    if cell or bare:
        return build()
    with ui.element("div").classes("tk-f"):
        ui.label(label).classes("tk-lb")
        return build()


def picker(
    label: str,
    chosen: Sequence[str],
    offered: Sequence[str],
    on_change: Callable[[list[str]], Any],
    *,
    none: str = "",
    unknown: Sequence[str] = (),
) -> None:
    """Several names out of a list: one chip each, tapped to take it away, and one to add.
    ``none`` says what holds when nothing is chosen; a name in ``unknown`` is marked."""
    with ui.element("div").classes("tk-f"):
        ui.label(label).classes("tk-lb")
        with ui.element("div").classes("tk-picker"):
            for name in chosen:
                taken = ui.element("button").classes("tk-chip tk-pick")
                if name in unknown:
                    taken.classes("tk-warn")
                taken.props["type"] = "button"
                taken.props["aria-label"] = f"Remove {name} from {label}"
                taken.on("click", lambda _, n=name: on_change([x for x in chosen if x != n]))
                with taken:
                    ui.label(f"{name} ×")
            left = [name for name in offered if name not in chosen]
            if left:
                add = ui.select(
                    {"": "+ Add" if chosen or not none else none} | {n: n for n in left},
                    value="",
                    on_change=lambda e: e.value and on_change([*chosen, e.value]),
                )
                add.props(
                    "borderless dense hide-bottom-space options-dense popup-content-class=tk-menu"
                )
                add.classes("tk-inp tk-add-to")
                add.props["aria-label"] = f"Add to {label}"
            elif not chosen:
                ui.label(none).classes("tk-mute")


class Segmented:
    """One choice out of a few, all in sight."""

    def __init__(
        self,
        label: str,
        value: str,
        options: Mapping[str, str],
        on_change: Callable[[str], Any],
        *,
        bare: bool = False,
    ) -> None:
        self.value = value
        self._on_change = on_change
        self.buttons: dict[str, ui.element] = {}
        with ui.element("div").classes("tk-f"):
            if not bare:
                ui.label(label).classes("tk-lb")
            group = ui.element("div").classes("tk-seg")
            group.props["role"] = "group"
            group.props["aria-label"] = label
            with group:
                for key, text in options.items():
                    element = ui.element("button")
                    element.props["type"] = "button"
                    element.on("click", lambda _, key=key: self._pick(key))
                    with element:
                        ui.label(text)
                    self.buttons[key] = element
        self._show()

    def set_value(self, value: str) -> None:
        """Show ``value`` as the picked one, without calling back."""
        self.value = value
        self._show()

    def _pick(self, key: str) -> None:
        if key != self.value:
            self.set_value(key)
            self._on_change(key)

    def _show(self) -> None:
        for key, element in self.buttons.items():
            element.props["aria-pressed"] = "true" if key == self.value else "false"
            element.update()


def segmented(
    label: str,
    value: str,
    options: Mapping[str, str],
    on_change: Callable[[str], Any],
    *,
    bare: bool = False,
) -> Segmented:
    """A segmented choice; ``options`` maps each value to its wording. A ``bare`` one shows no
    label above it."""
    return Segmented(label, value, options, on_change, bare=bare)
