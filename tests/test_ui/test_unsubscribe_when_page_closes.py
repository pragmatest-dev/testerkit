"""A page's subscriptions end when its client is deleted, not when its websocket merely drops
(a page that reconnects keeps its live badges)."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from testerkit.ui.shared import event_binding


class _Client:
    def __init__(self) -> None:
        self.on_delete_handlers: list[Callable[[], None]] = []
        self.on_disconnect_handlers: list[Callable[[], None]] = []

    def on_delete(self, handler: Callable[[], None]) -> None:
        self.on_delete_handlers.append(handler)

    def on_disconnect(self, handler: Callable[[], None]) -> None:
        self.on_disconnect_handlers.append(handler)


def test_subscriptions_end_when_the_client_is_deleted_not_when_the_socket_drops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _Client()
    monkeypatch.setattr(
        event_binding, "ui", SimpleNamespace(context=SimpleNamespace(client=client))
    )
    ended: list[str] = []
    event_binding.unsubscribe_when_page_closes(lambda: ended.append("a"), lambda: ended.append("b"))

    # A dropped websocket the page reconnects from changes nothing.
    for handler in client.on_disconnect_handlers:
        handler()
    assert ended == []

    for handler in client.on_delete_handlers:
        handler()
    assert ended == ["a", "b"]
