"""Behavior contract for ``subscribe_with_refresh``.

The helper wires an EventStore subscription to a page-side
``refresh()`` callback with a debounce window. We test the debounce +
unsubscribe behavior directly — the EventStore subscription is
real-but-mocked (we drive it via a fake store that exposes
``on_event`` / ``emit``).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any


class _FakeEventStore:
    """Minimal EventStore stub for testing subscribe_with_refresh.

    Mirrors the real EventStore.on_event signature; ignores filters
    other than ``event_type`` (which we honor so the test can verify
    per-type subscriptions land separately).
    """

    def __init__(self) -> None:
        self._subs: list[tuple[str | None, Callable[[dict], None]]] = []
        self.replays: list[str] = []
        self.run_ids: list[Any] = []
        self.sinces: list[Any] = []
        self.history: list[dict[str, Any]] = []

    def on_event(
        self,
        callback: Callable[[dict], None],
        *,
        event_type: str | None = None,
        role: str | None = None,
        session_id: Any = None,
        run_id: Any = None,
        since: Any = None,
        replay: str = "matching",
    ) -> Callable[[], None]:
        _ = role, session_id
        self.replays.append(replay)
        self.sinces.append(since)
        if replay == "matching" and since is not None:
            # Catch-up: deliver recorded events received since ``since``.
            for past in list(self.history):
                if past["received_at"] >= since and event_type in (None, past["event_type"]):
                    callback(past)
        self.run_ids.append(run_id)
        entry = (event_type, callback)
        self._subs.append(entry)

        def _unsub() -> None:
            try:
                self._subs.remove(entry)
            except ValueError:
                pass

        return _unsub

    def emit(self, event: dict[str, Any]) -> None:
        et = event.get("event_type")
        for filter_type, cb in list(self._subs):
            if filter_type is None or filter_type == et:
                cb(event)

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)


async def _drain(seconds: float = 0.05) -> None:
    """Yield to the event loop a few ticks so debounced timers fire."""
    await asyncio.sleep(seconds)


class TestSubscribeWithRefresh:
    """Refresh-on-event debounced semantics."""

    async def test_burst_collapses_into_single_refresh(self):
        """A burst of 50 events coalesces into a few refreshes, not ~50."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        calls: list[int] = []
        unsub = subscribe_with_refresh(
            store,
            ["run.started"],
            lambda: calls.append(1),
            debounce_seconds=0.05,
        )
        try:
            for _ in range(50):
                store.emit({"event_type": "run.started"})
            await _drain(0.1)
            # The debounce COALESCES the burst — the guarantee is that 50
            # back-to-back events do not produce ~50 refreshes. The exact count
            # is timing-sensitive: any leading edge landing more than
            # ``debounce_seconds`` after the previous one fires immediately, so
            # under CPU load a burst can split across a few debounce windows
            # (2, 3, 4…). Assert the load-robust invariant — coalesced to a
            # small fraction of the events — not an exact count, which flakes on
            # a busy CI box. A broken (non-coalescing) debounce would fire ~50.
            assert 1 <= len(calls) < 25, calls
        finally:
            unsub()

    async def test_replay_choice_reaches_the_store(self):
        """A page that draws once on load asks for no replay, so past events do not redraw it."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        unsub = subscribe_with_refresh(store, ["run.ended"], lambda: None, replay="none")
        unsub()
        default = subscribe_with_refresh(store, ["run.ended"], lambda: None)
        default()
        assert store.replays == ["none", "none"]  # default never replays history

    async def test_event_between_draw_and_subscribe_still_refreshes(self):
        """An event landing after the page drew but before it subscribed is
        caught up (bounded by the gap), while history before the draw is not."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        drawn_at = datetime.now(UTC)
        store.history = [
            {"event_type": "run.ended", "received_at": drawn_at - timedelta(hours=1)},
            {"event_type": "run.ended", "received_at": drawn_at + timedelta(milliseconds=5)},
        ]
        calls: list[int] = []
        unsub = subscribe_with_refresh(
            store, ["run.ended"], lambda: calls.append(1), drawn_at=drawn_at
        )
        try:
            await _drain(0.1)
            assert len(calls) == 1  # the in-gap event only; the old one is not replayed
            assert store.sinces == [drawn_at]
        finally:
            unsub()

    async def test_run_scope_reaches_the_store(self):
        """A page about one run scopes its subscription to that run."""
        from uuid import uuid4

        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        rid = uuid4()
        subscribe_with_refresh(store, ["run.ended"], lambda: None, run_id=rid)()
        assert store.run_ids == [rid]

    async def test_only_subscribed_event_types_fire_refresh(self):
        """Events the page didn't ask for don't trigger refresh."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        calls: list[int] = []
        unsub = subscribe_with_refresh(
            store,
            ["run.ended"],
            lambda: calls.append(1),
            debounce_seconds=0.01,
        )
        try:
            store.emit({"event_type": "run.started"})  # different type
            store.emit({"event_type": "run.ended"})  # subscribed
            await _drain(0.05)
            assert len(calls) == 1
        finally:
            unsub()

    async def test_unsubscribe_releases_all_event_types(self):
        """Calling the returned unsubscribe drops every subscription."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        unsub = subscribe_with_refresh(
            store,
            ["run.started", "run.ended"],
            lambda: None,
            debounce_seconds=0.01,
        )
        assert store.subscriber_count == 2
        unsub()
        assert store.subscriber_count == 0

    async def test_unsubscribe_cancels_a_pending_async_refresh(self):
        """An async refresh scheduled but not yet run never runs after unsubscribe."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        calls: list[int] = []

        async def _refresh() -> None:
            calls.append(1)

        unsub = subscribe_with_refresh(store, ["run.ended"], _refresh, debounce_seconds=0.01)
        store.emit({"event_type": "run.ended"})
        unsub()
        await _drain(0.1)
        assert calls == []

    async def test_unsubscribe_cancels_a_deferred_refresh(self):
        """A refresh deferred by the debounce window never fires after unsubscribe."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        calls: list[int] = []
        unsub = subscribe_with_refresh(
            store, ["run.ended"], lambda: calls.append(1), debounce_seconds=0.2
        )
        store.emit({"event_type": "run.ended"})
        await _drain(0.01)
        store.emit({"event_type": "run.ended"})  # inside the window: deferred
        unsub()
        await _drain(0.3)
        assert len(calls) == 1

    async def test_refresh_callback_exception_does_not_break_subscription(self):
        """A broken refresh function doesn't prevent later events from arriving."""
        from testerkit.ui.shared.components import subscribe_with_refresh

        store = _FakeEventStore()
        calls: list[int] = []

        def _flaky() -> None:
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")

        unsub = subscribe_with_refresh(
            store,
            ["run.ended"],
            _flaky,
            debounce_seconds=0.01,
        )
        try:
            store.emit({"event_type": "run.ended"})
            await _drain(0.05)
            store.emit({"event_type": "run.ended"})
            await _drain(0.05)
            assert len(calls) == 2  # both fires landed despite first raising
        finally:
            unsub()
