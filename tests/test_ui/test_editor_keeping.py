"""A redraw keeps what stays the same, so a click that is on its way is not lost.

NiceGUI drops an event for an element or a listener that is gone, which is what these look
at: the ids the browser holds before a redraw, and what an event sent with them does after it.
"""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor, limits
from tests.test_ui.test_editor_part_page import _type
from tests.test_ui.test_editor_sequence_history import _root
from tests.test_ui.test_editor_sequences import _project

_SEQ = """\
steps:
  - name: rail
    test: tests/test_board.py::test_rail
    limits: {v_rail: {low: 3.0, high: 3.6, unit: V}}
  - name: two
    test: tests/test_board.py::test_two
"""


def _open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    return ws


def _held(user: User) -> dict[str, tuple[int, str]]:
    """What the browser would send for each control: its id and the id of its click."""
    assert user.client is not None
    found = {}
    for element in user.client.elements.values():
        for listener_id, listener in element._event_listeners.items():
            if listener.type == "click":
                name = element.props.get("aria-label") or _text(element)
                found.setdefault(name, (element.id, listener_id))
            if listener.type == "focusout":
                found[element.props.get("aria-label")] = (element.id, listener_id)
    return found


def _text(element: ui.element) -> str:
    text = element._text or element.props.get("label") or ""
    return str(text) + "".join(_text(c) for s in element.slots.values() for c in s.children)


def _click(user: User, held: tuple[int, str]) -> None:
    assert user.client is not None
    user.client.handle_event({"id": held[0], "listener_id": held[1], "args": []})


def _selected(user: User) -> str:
    assert user.client is not None
    return next(
        _text(e)
        for e in user.client.elements.values()
        if "tk-ptab" in e.classes and e.props.get("aria-selected") == "true"
    )


async def test_a_change_keeps_the_controls_the_browser_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _open(tmp_path, monkeypatch)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Limits", retries=50)
        await asyncio.sleep(0.2)
        before = _held(user)
        _type(user, "v_rail: Low", "3.1")
        await user.should_see("rail: limit of v_rail changed", retries=50)
        after = _held(user)
        kept = ("Params", "Limits", "History", "Properties", "Delete", "Move down")
        for name in (*kept, "v_rail: Low", "v_rail: High", "v_rail: Unit"):
            assert after[name] == before[name], name
        _click(user, before["History"])
        assert _selected(user) == "History"
        # a row and its cells stay too
        assert after["rail v_rail high"] == before["rail v_rail high"]
    assert "low: 3.1" in ws.text("sequence", "seq")


async def test_another_item_keeps_only_the_tabs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _open(tmp_path, monkeypatch)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Limits", retries=50)
        before = _held(user)
        _click(user, before["two"])
        await asyncio.sleep(0.2)
        after = _held(user)
        assert after["Limits"] == before["Limits"]
        assert after["Delete"] != before["Delete"]
        _click(user, before["Delete"])  # meant for rail, which is no longer shown
        await asyncio.sleep(0.2)
    assert "name: rail" in ws.text("sequence", "seq")
    assert "name: two" in ws.text("sequence", "seq")


async def test_the_late_answer_of_past_results_keeps_the_panel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open(tmp_path, monkeypatch)
    release = threading.Event()

    def slow(*_args: object) -> set[str]:
        release.wait(timeout=10)
        return {"v_past"}

    monkeypatch.setattr(limits, "past_names", slow)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Limits", retries=50)
        await asyncio.sleep(0.3)
        before = _held(user)
        release.set()
        await asyncio.sleep(0.5)
        after = _held(user)
        assert _suggested(user, "Add a measurement") == ["v_past"]
    assert after == before


def _suggested(user: User, label: str) -> list[str]:
    assert user.client is not None
    field = next(e for e in user.client.elements.values() if e.props.get("aria-label") == label)
    return list(field.props.get("_autocomplete") or [])


def _save_click(user: User, shown: dict[str, str]) -> None:
    """A click on the top bar's Save, with what the browser says its fields show."""
    assert user.client is not None
    buttons = [e for e in user.client.elements.values() if e.props.get("title") is not None]
    [save] = [e for e in buttons if isinstance(e, ui.button) and e.text == "Save"]
    for listener_id, listener in save._event_listeners.items():
        if listener.type == "click":
            event = {"id": save.id, "listener_id": listener_id, "args": [json.dumps(shown)]}
            user.client.handle_event(event)


async def test_save_waits_for_a_text_the_server_never_got(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _open(tmp_path, monkeypatch)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Limits", retries=50)
        _type(user, "v_rail: Low", "3.1")
        await user.should_see("limit of v_rail changed", retries=50)
        [low] = [
            e for e in user.find(kind=ui.input).elements if e.props["aria-label"] == "v_rail: Low"
        ]
        _save_click(user, {low.html_id: "3.15"})
        await user.should_see(
            "the server does not have “3.15”, which v_rail: Low shows", retries=50
        )
        _save_click(user, {low.html_id: "3.1"})
        await user.should_see("1 file changed", retries=100)
    assert "low: 3.1" in ws.text("sequence", "seq")


def test_what_socket_io_holds_at_a_disconnect_is_sent_after_an_accepted_handshake() -> None:
    from testerkit.ui.shared import layout

    script = layout._HOLD_UNTIL_HANDSHAKE
    assert "sendBuffer.splice" in script
    assert '!["handshake", "ack"]' in script
    assert "else window.did_handshake = false" in script
