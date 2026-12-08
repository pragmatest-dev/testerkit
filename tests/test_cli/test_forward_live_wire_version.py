"""A server that does not take the bench's live wire version (Y218 (133)): every live route
(runs, events, channels, files) stops retrying it, logs ONE clear error, keeps what is queued,
and resumes once the versions match. The rejection is the paired server's 422 whose detail
reads ``unsupported live wire version N``."""

from __future__ import annotations

import io
import logging
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import pytest

from testerkit.cli import forward_cmd
from tests.test_cli import (
    test_forward_live as runs_tests,
)
from tests.test_cli import (
    test_forward_live_channels as channels_tests,
)
from tests.test_cli import (
    test_forward_live_events as events_tests,
)
from tests.test_cli import (
    test_forward_live_files as files_tests,
)

# The paired server's rejection, word for word: testerkit_server/live_store.py
# ``validate_push`` (line 137: "unsupported live wire version {push.v}"; line 140: "unsupported
# live doc version {doc.v}") and the three live routes in testerkit_server/saas_app.py (lines
# 1627, 1657, 1687). The server is not importable here, so these strings are pinned. Nothing
# in the server's tests or the ``server-compat`` gate checks this wording: if the server's text
# changes, update these strings (the bench otherwise falls back to its ordinary retry).
_REFUSAL = b'{"detail":"unsupported live wire version 2"}'
_REFUSAL_NAMING_ITS_VERSION = b'{"detail":"unsupported live wire version 2; this server accepts 1"}'


def _refusal(code: int = 422, body: bytes = _REFUSAL) -> urllib.error.HTTPError:
    """A fresh error per request, as the server answers each one."""
    return urllib.error.HTTPError("http://x", code, "err", {}, io.BytesIO(body))  # type: ignore[arg-type]


@dataclass
class _Route:
    """One live route under test: how to make its pusher, feed it, and tell what it sent."""

    name: str
    make: Callable[[Callable[[Any], Any], Any], Any]  # (post, clock) -> pusher
    clock: Callable[[], Any]
    feed: Callable[[Any], None]
    advance: Callable[[Any, float], None]
    sent: Callable[[Any], int]  # units the fake server accepted so far


def _runs() -> tuple[_Route, Any]:
    server = runs_tests.FakeServer()

    return _Route(
        "runs",
        lambda post, clock: runs_tests.LivePusher(
            post,
            clock=clock,
            perf=lambda: 0.0,
            wall_ns=lambda: 1,
            settings=runs_tests.LiveSettings(min_interval_s=0.0),
        ),
        runs_tests.FakeClock,
        lambda p: runs_tests._feed(p, [runs_tests.run_started(), *runs_tests._sweep(2)]),
        lambda clock, seconds: setattr(clock, "t", clock.t + seconds),
        lambda s: len(s.pushes),
    ), server


def _events() -> tuple[_Route, Any]:
    server = events_tests.FakeServer()
    return _Route(
        "events",
        lambda post, clock: events_tests._pusher(cast(Any, post), clock),
        events_tests.FakeClock,
        lambda p: p.on_event(events_tests._evt(0)),
        lambda clock, seconds: setattr(clock, "now", clock.now + seconds),
        lambda s: len(s.ids()),
    ), server


def _channels() -> tuple[_Route, Any]:
    server = channels_tests.FakeServer()
    return _Route(
        "channels",
        lambda post, clock: channels_tests._pusher(cast(Any, post), clock),
        channels_tests.FakeClock,
        lambda p: p.on_batch(channels_tests._batch(range(0, 2))),
        lambda clock, seconds: setattr(clock, "now", clock.now + seconds),
        lambda s: len(s.offsets()),
    ), server


def _files() -> tuple[_Route, Any]:
    server = files_tests.FakeServer()
    return _Route(
        "files",
        lambda post, clock: files_tests._pusher(cast(Any, post), clock),
        files_tests.FakeClock,
        lambda p: p.on_catalog_row(files_tests._row()),
        lambda clock, seconds: setattr(clock, "now", clock.now + seconds),
        lambda s: len(s.pushes),
    ), server


@pytest.mark.parametrize("make", [_runs, _events, _channels, _files])
def test_a_refused_wire_version_stops_retrying_logs_once_keeps_the_data_and_resumes(
    make: Callable[[], tuple[_Route, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    route, server = make()
    clock = route.clock()
    refusing = True
    attempts: list[int] = []

    def post(push: Any) -> Any:
        attempts.append(1)
        if refusing:
            raise _refusal()
        return server(push)

    pusher = route.make(post, clock)
    caplog.set_level(logging.WARNING, logger=forward_cmd.log.name)
    route.feed(pusher)
    pusher.tick()
    assert len(attempts) == 1 and route.sent(server) == 0

    # Not asked again for minutes (the ordinary backoff is seconds), however often it ticks.
    for _ in range(5):
        route.advance(clock, 31)
        pusher.tick()
    assert len(attempts) == 1, "retried inside the wire-version pause"

    # One error per episode, naming the versions and that one side must be upgraded.
    route.advance(clock, 300)
    pusher.tick()
    assert len(attempts) == 2  # asked again: the server may have been upgraded
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1, [r.getMessage() for r in errors]
    text = errors[0].getMessage()
    assert f"live {route.name}" in text and "wire version" in text  # each route's own version
    # This server does not say which version it takes: the error says it refused ours.
    assert "refused this testerkit's wire version" in text and "did not say" in text
    assert "upgrade" in text.lower() and "queued data is kept" in text

    # Versions match (the server was upgraded): what was queued goes out, and it says so.
    refusing = False
    route.advance(clock, 301)
    pusher.tick()
    assert route.sent(server) > 0, "the queued data was not kept"
    assert any("match again" in r.getMessage() for r in caplog.records)


def test_only_the_servers_wire_version_refusal_is_recognised() -> None:
    gate = forward_cmd._WireGate("runs", 2)
    assert not gate.refused(_refusal(500))  # a server error is an ordinary failure
    assert not gate.refused(_refusal(422, b'{"detail":[{"msg":"field required"}]}'))
    assert not gate.refused(ValueError("unsupported live wire version 2"))
    assert gate.refused(_refusal(422, b'{"detail":"unsupported live doc version 1"}'))


def test_a_refusal_that_names_the_servers_version_names_both(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gate = forward_cmd._WireGate("runs", 2)
    caplog.set_level(logging.ERROR, logger=forward_cmd.log.name)
    assert gate.refused(_refusal(422, _REFUSAL_NAMING_ITS_VERSION))
    text = caplog.records[0].getMessage()
    assert "speaks wire version 2" in text and "server accepts version 1" in text
    assert "upgrade whichever side is older" in text.lower()


def test_a_refusal_that_does_not_name_the_servers_version_says_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gate = forward_cmd._WireGate("runs", 2)
    caplog.set_level(logging.ERROR, logger=forward_cmd.log.name)
    assert gate.refused(_refusal())
    text = caplog.records[0].getMessage()
    assert "refused this testerkit's wire version 2" in text and "accepts version" not in text
    assert "upgrade whichever side is older" in text.lower()
