"""The limits of a forced stop hold when the computer's clock is set forward meanwhile."""

from __future__ import annotations

import threading
import time

import pytest

from testerkit.pytest_plugin import stop_signals


class _EarlyThread(threading.Thread):
    """Its ``join`` ends early, as it does on some Pythons when the clock is set forward."""

    def join(self, timeout: float | None = None) -> None:
        super().join(None if timeout is None else timeout / 10)


def test_a_disconnect_gets_its_whole_time() -> None:
    thread = _EarlyThread(target=time.sleep, args=(0.3,), daemon=True)
    thread.start()
    stop_signals._join_until(thread, time.monotonic() + 5)
    assert not thread.is_alive()


def test_a_disconnect_that_hangs_ends_at_the_limit() -> None:
    thread = _EarlyThread(target=time.sleep, args=(5,), daemon=True)
    thread.start()
    started = time.monotonic()
    stop_signals._join_until(thread, started + 0.3)
    assert 0.3 <= time.monotonic() - started < 3


def test_the_process_ends_only_after_the_whole_grace_period(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ended: list[float] = []
    # What ``threading.Timer`` waits with.
    monkeypatch.setattr(threading.Event, "wait", lambda *_a, **_k: False)
    started = time.monotonic()
    stop_signals._exit_after(0.3, lambda _code: ended.append(time.monotonic()))
    assert ended[0] - started >= 0.3
