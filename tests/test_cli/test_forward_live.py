"""The live pusher in ``testerkit forward`` (docs/41 §3.4, §8 T3): event-driven sending with a fake
clock, drop-on-failure, eviction, the HTTP call, and the ``--live/--no-live`` flag.
The server side does not exist yet, so every push goes to a fake."""

from __future__ import annotations

import email.message
import io
import json
import threading
import time
import urllib.error
from typing import Any
from uuid import UUID

import duckdb
import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from testerkit.cli import forward_cmd
from testerkit.cli.forward_cmd import LivePusher, LiveSettings, _post_live
from testerkit.cli.root import main
from testerkit.data.events import RunMaterialized, StepStarted
from testerkit.data.live_projection import LiveRunProjection
from testerkit.data.live_rows import LivePush, LivePushResponse
from tests.test_data.live_streams import (
    RUN_ID,
    SESSION_ID,
    _step_kwargs,
    as_dicts,
    representative_events,
    run_started,
    swept_step_events,
    ts,
)

RID = str(RUN_ID)


class FakeClock:
    """Monotonic clock the test advances by hand; also the ``perf`` clock."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class FakeServer:
    """Records pushes; answers from ``responses`` (default: 200, unwatched)."""

    def __init__(self) -> None:
        self.pushes: list[LivePush] = []
        self.response = LivePushResponse()
        self.fail = False
        self.attempts = 0

    def __call__(self, push: LivePush) -> LivePushResponse:
        self.attempts += 1
        if self.fail:
            raise urllib.error.URLError("boom")
        self.pushes.append(push)
        return self.response


def _no_floor(kw: dict[str, Any]) -> dict[str, Any]:
    """Pin ``min_interval_seconds=0`` unless the test sets it: the default 3.5 s floor is the
    subject of its own tests, not of the cadence/cap/backoff ones."""
    settings = kw.get("settings") or LiveSettings()
    if "min_interval_seconds" not in settings.model_fields_set:
        settings = settings.model_copy(update={"min_interval_seconds": 0.0})
    return {**kw, "settings": settings}


def _pusher(clock: FakeClock, server: FakeServer, **kw: Any) -> LivePusher:
    # A frozen ``perf`` clock: projection cost 0, so the 5 % CPU self-limit stays out of
    # the way of the cadence tests (it has its own test).
    return LivePusher(server, clock=clock, perf=lambda: 0.0, wall_ns=lambda: 1, **_no_floor(kw))


def _feed(pusher: LivePusher, events: list[Any]) -> None:
    for evt in as_dicts(events):
        pusher.on_event(evt)


def _sweep(n: int, *, t: float = 1, finish: bool = False) -> list[Any]:
    return swept_step_events("sweep", 0, vectors=n, t=t, finish=finish)


def test_a_change_is_sent_immediately_and_idle_sends_nothing() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(2)])
    pusher.tick()
    assert len(server.pushes) == 1  # no added delay
    assert server.pushes[0].header is not None and server.pushes[0].manifest is not None

    clock.t = 0.5
    _feed(pusher, _sweep(3)[-3:])  # no throttle: the next change goes out at once
    pusher.tick()
    assert len(server.pushes) == 2
    for t in (1.0, 10.0, 44.9):  # idle: nothing is sent until the keep-alive
        clock.t = t
        pusher.tick()
    assert len(server.pushes) == 2


def test_watched_flag_is_ignored() -> None:
    clock, server = FakeClock(), FakeServer()
    server.response = LivePushResponse(watched=True)
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    clock.t = 0.01
    _feed(pusher, _sweep(2)[-3:])
    pusher.tick()
    assert len(server.pushes) == 2  # same as unwatched: sent when produced
    clock.t = 44.0
    pusher.tick()
    assert len(server.pushes) == 2  # and no 1 s heartbeat either


def test_changes_during_an_in_flight_push_are_coalesced_into_one_follow_up() -> None:
    clock = FakeClock()
    server = FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    mid_flight = True
    inner = server.__call__

    def slow_post(push: LivePush) -> LivePushResponse:
        nonlocal mid_flight
        if mid_flight:  # three more changes land while this send is in flight
            mid_flight = False
            for n in (2, 3, 4):
                _feed(pusher, _sweep(n)[-3:])
        return inner(push)

    pusher._post = slow_post
    pusher.tick()
    assert len(server.pushes) == 1
    pusher.tick()  # the moment it completes: ONE follow-up carrying all three
    assert len(server.pushes) == 2
    pusher.tick()
    assert len(server.pushes) == 2


def test_linger_packs_changes_before_sending() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server, settings=LiveSettings(linger_seconds=0.2))
    _feed(pusher, [run_started(), *_sweep(1)])
    deadline = pusher.tick()
    assert server.pushes == [] and deadline == pytest.approx(0.2)
    clock.t = 0.1
    _feed(pusher, _sweep(2)[-3:])  # packed into the same push; the window does not restart
    pusher.tick()
    assert server.pushes == []
    clock.t = 0.2
    pusher.tick()
    assert len(server.pushes) == 1
    assert len(server.pushes[0].upserts) >= 2


def test_keepalive_fires_after_the_quiet_period_and_is_header_only() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    assert pusher.tick() == pytest.approx(45.0)  # the only clock: the keep-alive deadline
    clock.t = 44.9
    pusher.tick()
    assert len(server.pushes) == 1
    clock.t = 45.0
    pusher.tick()
    lease = server.pushes[1]
    assert lease.header is not None and not lease.upserts and not lease.deletes
    assert lease.header.state == "running"
    clock.t = 89.9
    pusher.tick()
    assert len(server.pushes) == 2  # the keep-alive restarts the quiet clock


def test_keepalive_is_tunable() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server, settings=LiveSettings(keepalive_after_seconds=10))
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    clock.t = 10.0
    pusher.tick()
    assert len(server.pushes) == 2 and not server.pushes[1].upserts


def test_busy_runs_renew_the_lease_with_their_pushes_and_never_keepalive() -> None:
    """Regression of the 30 s header heartbeat: a run whose rows change every few
    seconds keeps its lease through those pushes, so no header-only push is needed."""
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    for i in range(2, 40):  # a new sweep point every 5 s for ~3 minutes
        clock.t = 5.0 * (i - 1)
        _feed(pusher, _sweep(i)[-3:])
        pusher.tick()
    assert all(p.upserts or p.deletes for p in server.pushes)  # no keep-alive among them
    assert pusher.stats.keepalives == 0


def test_failed_push_is_dropped_and_retried_after_a_backoff() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(2)])
    server.fail = True
    pusher.tick()  # must not raise
    assert server.pushes == []
    server.fail = False
    clock.t = 0.5
    pusher.tick()
    assert server.pushes == []  # inside the 1 s retry gap
    clock.t = 1.0
    pusher.tick()
    assert len(server.pushes) == 1
    push = server.pushes[0]
    assert push.manifest is not None and len(push.upserts) == len(push.manifest)


def test_failing_server_is_not_hammered() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    server.fail = True
    _feed(pusher, _sweep(2)[-3:])
    for step in range(0, 600):  # ticks every 0.1 s for 60 s
        clock.t = step / 10
        pusher.tick()
    assert server.attempts - 1 <= 8  # exponential backoff, capped at 30 s


def test_finalized_response_stops_pushing_that_run() -> None:
    clock, server = FakeClock(), FakeServer()
    server.response = LivePushResponse(finalized=True)
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    assert len(server.pushes) == 1
    for t in (5.0, 40.0, 100.0):
        clock.t = t
        _feed(pusher, _sweep(2)[-3:])
        pusher.tick()
    assert len(server.pushes) == 1


def test_run_materialized_evicts_and_stops_pushing() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    _feed(
        pusher,
        [
            RunMaterialized(
                session_id=SESSION_ID, run_id=RUN_ID, materializer="parquet", destination="x"
            )
        ],
    )
    clock.t = 100.0
    pusher.tick()
    assert len(server.pushes) == 1  # not even a keep-alive


def test_resync_response_makes_the_next_push_carry_the_manifest() -> None:
    clock, server = FakeClock(), FakeServer()
    server.response = LivePushResponse(resync=True)
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    server.response = LivePushResponse()
    clock.t = 5.0
    _feed(pusher, _sweep(2)[-3:])
    pusher.tick()
    assert server.pushes[1].manifest is not None
    clock.t = 10.0
    _feed(pusher, _sweep(3)[-3:])
    pusher.tick()
    assert server.pushes[2].manifest is None


def test_stale_response_is_not_committed() -> None:
    clock, server = FakeClock(), FakeServer()
    server.response = LivePushResponse(stale=True)
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    server.response = LivePushResponse()
    clock.t = 5.0
    pusher.tick()
    assert len(server.pushes) == 2
    assert {d.row_id for d in server.pushes[1].upserts} == {
        d.row_id for d in server.pushes[0].upserts
    }


def test_expensive_projection_sets_a_minimum_gap_of_20x_the_cost() -> None:
    """Self-limit (docs/41 §3.4): projection + diff over 5 % of the time between pushes
    => a gap of 20 x cost, expressed as a deadline, not a tick. The first pass of a run
    is a one-off catch-up and is not counted."""
    clock, server = FakeClock(), FakeServer()
    perf_calls = iter(x * 0.5 for x in range(1000))  # every measured pass costs 0.5 s
    pusher = LivePusher(
        server,
        settings=LiveSettings(
            max_gate_seconds=60, min_interval_seconds=0
        ),  # high cap: this test is about the 20 x gap
        clock=clock,
        perf=lambda: next(perf_calls),
        wall_ns=lambda: 1,
    )
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    assert len(server.pushes) == 1  # first pass cost is ignored: no gap
    clock.t = 1.0
    _feed(pusher, _sweep(2)[-3:])
    pusher.tick()
    assert len(server.pushes) == 2  # this pass is measured: 0.5 s => gap of 10 s
    clock.t = 5.0
    _feed(pusher, _sweep(3)[-3:])
    deadline = pusher.tick()
    assert len(server.pushes) == 2 and deadline == pytest.approx(11.0)
    clock.t = 11.0
    pusher.tick()
    assert len(server.pushes) == 3


def _costly_pusher(clock: FakeClock, server: FakeServer, cost_s: float, **kw: Any) -> LivePusher:
    """A pusher whose every measured projection pass costs ``cost_s`` seconds."""
    perf_calls = iter(x * cost_s for x in range(1000))
    return LivePusher(
        server, clock=clock, perf=lambda: next(perf_calls), wall_ns=lambda: 1, **_no_floor(kw)
    )


def _prime(pusher: LivePusher, clock: FakeClock, server: FakeServer, at: float = 1.0) -> None:
    """The first push (a one-off catch-up, not measured), then a measured one at ``at``."""
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    clock.t = at
    _feed(pusher, _sweep(2)[-3:])
    pusher.tick()
    assert len(server.pushes) == 2


def test_the_gate_is_capped_at_max_gate_seconds() -> None:
    """A 0.5 s projection would gate for 10 s; the default 5 s cap wins."""
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.5)
    _prime(pusher, clock, server)
    assert pusher.stats.gate_capped == 1
    clock.t = 5.0
    _feed(pusher, _sweep(3)[-3:])
    deadline = pusher.tick()
    assert len(server.pushes) == 2 and deadline == pytest.approx(6.0)  # 1.0 + 5, not 11
    clock.t = 6.0
    pusher.tick()
    assert len(server.pushes) == 3


def test_a_fast_projection_is_gated_by_the_share_not_the_cap() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.1)  # 0.1 / 0.05 = 2 s < 5 s
    _prime(pusher, clock, server)
    assert pusher.stats.gate_capped == 0
    clock.t = 1.5
    _feed(pusher, _sweep(3)[-3:])
    deadline = pusher.tick()
    assert len(server.pushes) == 2 and deadline == pytest.approx(3.0)


def test_a_projection_at_or_above_the_cap_leaves_no_wait() -> None:
    """P2: a projection of 5 s or more (cap 5 s) gates for exactly the cap, which has
    already elapsed by the time the next push is due, so pushes go back to back."""
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 6.0)
    _prime(pusher, clock, server)
    # The measured pass took 6 s of wall time; the gate (5 s) is shorter than that.
    clock.t = 6.0
    _feed(pusher, _sweep(3)[-3:])
    pusher.tick()
    assert len(server.pushes) == 3


def test_the_cap_never_shortens_a_retry_backoff() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.5, settings=LiveSettings(max_gate_seconds=0.1))
    _prime(pusher, clock, server)
    server.fail = True
    clock.t = 2.0
    _feed(pusher, _sweep(3)[-3:])
    pusher.tick()  # fails: retry_at = 3.0 (1 s backoff), longer than the 0.1 s gate
    server.fail = False
    clock.t = 2.5
    pusher.tick()
    assert len(server.pushes) == 2
    clock.t = 3.0
    pusher.tick()
    assert len(server.pushes) == 3


def test_keepalive_still_fires_after_a_capped_gate() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.5)
    _prime(pusher, clock, server)
    clock.t = 1.0 + 45.0
    pusher.tick()
    assert len(server.pushes) == 3 and not server.pushes[2].upserts


def test_the_push_log_reports_projection_and_gate(caplog: pytest.LogCaptureFixture) -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.5)
    with caplog.at_level("DEBUG", logger=forward_cmd.log.name):
        _prime(pusher, clock, server)
    assert "projection_ms=500.0 gate_ms=5000.0" in caplog.text


def test_cpu_share_and_max_gate_resolve_flag_then_env_then_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TESTERKIT_LIVE_CPU_SHARE", raising=False)
    monkeypatch.delenv("TESTERKIT_LIVE_MAX_GATE_SECONDS", raising=False)
    d = LiveSettings.resolve()
    assert (d.cpu_share, d.max_gate_seconds) == (0.05, 5.0)
    monkeypatch.setenv("TESTERKIT_LIVE_CPU_SHARE", "0.2")
    monkeypatch.setenv("TESTERKIT_LIVE_MAX_GATE_SECONDS", "9")
    e = LiveSettings.resolve()
    assert (e.cpu_share, e.max_gate_seconds) == (0.2, 9.0)
    f = LiveSettings.resolve(cpu_share=0.5, max_gate_seconds=2)
    assert (f.cpu_share, f.max_gate_seconds) == (0.5, 2.0)  # flag wins
    monkeypatch.setenv("TESTERKIT_LIVE_MAX_GATE_SECONDS", "junk")
    assert LiveSettings.resolve().max_gate_seconds == 5.0


def test_cpu_share_and_max_gate_bounds_are_enforced() -> None:
    for kw in (
        {"cpu_share": 0},
        {"cpu_share": 1.5},
        {"max_gate_seconds": 0},
        {"max_gate_seconds": -1},
    ):
        with pytest.raises(ValidationError):
            LiveSettings.model_validate(kw)
    assert LiveSettings(cpu_share=1).cpu_share == 1


def test_forward_has_the_gate_flags() -> None:
    names = {p.name: p for p in forward_cmd.forward.params}
    assert names["live_cpu_share"].opts == ["--live-cpu-share"]
    assert names["live_max_gate_seconds"].opts == ["--live-max-gate-seconds"]
    out = CliRunner().invoke(main, ["forward", "--help"]).output
    assert "TESTERKIT_LIVE_CPU_SHARE" in out and "TESTERKIT_LIVE_MAX_GATE_SECONDS" in out


def test_default_min_interval_is_a_3_5_second_floor() -> None:
    assert LiveSettings().min_interval_seconds == 3.5
    clock, server = FakeClock(), FakeServer()
    # A fast fold (0.01 s projection, a 0.2 s CPU wait) is held to the 3.5 s floor.
    pusher = LivePusher(
        server,
        settings=LiveSettings(),
        clock=clock,
        perf=iter(x * 0.01 for x in range(1000)).__next__,
        wall_ns=lambda: 1,
    )
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    assert len(server.pushes) == 1
    clock.t = 1.0
    _feed(pusher, _sweep(2)[-3:])
    assert pusher.tick() == pytest.approx(3.5)  # first push at t=0 + the 3.5 s floor
    assert len(server.pushes) == 1  # held back by the floor, not sent


def test_a_zero_min_interval_leaves_the_gate_unchanged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert LiveSettings(min_interval_seconds=0).min_interval_seconds == 0
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.1)  # 2 s gate
    with caplog.at_level("DEBUG", logger=forward_cmd.log.name):
        _prime(pusher, clock, server)
    assert "gate_ms=2000.0" in caplog.text
    clock.t = 1.5
    _feed(pusher, _sweep(3)[-3:])
    assert pusher.tick() == pytest.approx(3.0)


def test_a_min_interval_above_the_cpu_wait_sets_the_wait(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.1, settings=LiveSettings(min_interval_seconds=3.5))
    with caplog.at_level("DEBUG", logger=forward_cmd.log.name):
        _prime(pusher, clock, server, at=3.5)  # CPU wait 2 s, floor 3.5 s (also after push 1)
    assert "gate_ms=3500.0" in caplog.text
    assert pusher.stats.gate_capped == 0
    clock.t = 4.0
    _feed(pusher, _sweep(3)[-3:])
    assert pusher.tick() == pytest.approx(7.0)
    assert len(server.pushes) == 2
    clock.t = 7.0
    pusher.tick()
    assert len(server.pushes) == 3


def test_a_min_interval_below_the_cpu_wait_does_nothing() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(clock, server, 0.1, settings=LiveSettings(min_interval_seconds=1.0))
    _prime(pusher, clock, server)  # CPU wait 2 s > floor 1 s
    clock.t = 1.5
    _feed(pusher, _sweep(3)[-3:])
    assert pusher.tick() == pytest.approx(3.0)
    assert len(server.pushes) == 2


def test_the_floor_lifts_a_capped_gate_and_still_counts_the_cap() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(
        clock, server, 0.5, settings=LiveSettings(max_gate_seconds=1.0, min_interval_seconds=2.5)
    )
    _prime(pusher, clock, server, at=2.5)  # uncapped 10 s > cap 1 s: counted; floor 2.5 s wins
    assert pusher.stats.gate_capped == 1
    clock.t = 3.0
    _feed(pusher, _sweep(3)[-3:])
    assert pusher.tick() == pytest.approx(5.0)


def test_a_lone_change_after_a_quiet_period_goes_out_immediately() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server, settings=LiveSettings(min_interval_seconds=30))
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    assert len(server.pushes) == 1  # the first push is not delayed
    clock.t = 100.0  # well past the floor: quiet period
    _feed(pusher, _sweep(2)[-3:])
    pusher.tick()
    assert len(server.pushes) == 2  # no added delay
    clock.t = 101.0
    _feed(pusher, _sweep(3)[-3:])
    pusher.tick()
    assert len(server.pushes) == 2  # the NEXT push waits for the floor
    clock.t = 130.0
    pusher.tick()
    assert len(server.pushes) == 3


def test_the_floor_never_shortens_a_retry_backoff() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _costly_pusher(
        clock, server, 0.5, settings=LiveSettings(max_gate_seconds=0.1, min_interval_seconds=0.1)
    )
    _prime(pusher, clock, server)
    server.fail = True
    clock.t = 2.0
    _feed(pusher, _sweep(3)[-3:])
    pusher.tick()  # fails: retry_at = 3.0 (1 s backoff), longer than the 0.1 s floor
    server.fail = False
    clock.t = 2.5
    pusher.tick()
    assert len(server.pushes) == 2
    clock.t = 3.0
    pusher.tick()
    assert len(server.pushes) == 3


def test_run_ended_bypasses_the_floor() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server, settings=LiveSettings(min_interval_seconds=1000))
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    assert len(server.pushes) == 1
    clock.t = 1.0
    _feed(pusher, representative_events(ended=True)[-1:])
    clock.t = 1.1  # far inside the 1000 s floor
    pusher.tick()
    header = server.pushes[-1].header
    assert len(server.pushes) == 2 and header is not None and header.state == "ended"


def test_min_interval_resolves_flag_then_env_then_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TESTERKIT_LIVE_MIN_INTERVAL_SECONDS", raising=False)
    assert LiveSettings.resolve().min_interval_seconds == 3.5
    monkeypatch.setenv("TESTERKIT_LIVE_MIN_INTERVAL_SECONDS", "2.5")
    assert LiveSettings.resolve().min_interval_seconds == 2.5
    assert LiveSettings.resolve(min_interval_seconds=1.0).min_interval_seconds == 1.0  # flag wins
    assert (
        LiveSettings.resolve(min_interval_seconds=0).min_interval_seconds == 0
    )  # explicit 0 beats env
    monkeypatch.setenv("TESTERKIT_LIVE_MIN_INTERVAL_SECONDS", "junk")
    assert LiveSettings.resolve().min_interval_seconds == 3.5  # junk falls through to the default


def test_min_interval_bound_rejects_negative_and_the_flag_exists() -> None:
    with pytest.raises(ValidationError):
        LiveSettings.model_validate({"min_interval_seconds": -1})
    assert LiveSettings(min_interval_seconds=0).min_interval_seconds == 0
    names = {p.name: p for p in forward_cmd.forward.params}
    assert names["live_min_interval_seconds"].opts == ["--live-min-interval-seconds"]
    out = CliRunner().invoke(main, ["forward", "--help"]).output
    assert "TESTERKIT_LIVE_MIN_INTERVAL_SECONDS" in out


def test_explicit_zero_linger_is_honoured_over_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_LIVE_LINGER_SECONDS", "0.3")
    assert LiveSettings.resolve(linger_seconds=0).linger_seconds == 0
    assert LiveSettings.resolve().linger_seconds == 0.3
    monkeypatch.setenv("TESTERKIT_LIVE_LINGER_SECONDS", "0")
    assert LiveSettings.resolve().linger_seconds == 0
    monkeypatch.setenv("TESTERKIT_LIVE_LINGER_SECONDS", "junk")
    assert LiveSettings.resolve().linger_seconds == 0  # default


def test_run_ended_pushes_the_final_state_immediately() -> None:
    """RunEnded bypasses linger and gates: the ended header goes out on the same tick."""
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server, settings=LiveSettings(linger_seconds=5))
    _feed(pusher, representative_events(ended=False))
    pusher.tick()
    assert server.pushes == []  # lingering
    _feed(pusher, representative_events(ended=True)[-1:])
    clock.t = 0.1
    pusher.tick()
    header = server.pushes[-1].header
    assert header is not None and header.state == "ended" and header.run.outcome == "failed"


def test_materialized_flushes_the_ended_state_then_evicts() -> None:
    """RunEnded and run.materialized arrive back to back (the local materialization
    takes milliseconds): the ended state still goes out once before pushing stops."""
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, representative_events(ended=False))
    pusher.tick()
    _feed(pusher, representative_events(ended=True)[-1:])
    _feed(
        pusher,
        [
            RunMaterialized(
                session_id=SESSION_ID, run_id=RUN_ID, materializer="parquet", destination="x"
            )
        ],
    )
    clock.t = 0.1
    pusher.tick()
    assert len(server.pushes) == 2
    ended = server.pushes[1].header
    assert ended is not None and ended.state == "ended"
    clock.t = 100.0
    pusher.tick()
    assert len(server.pushes) == 2  # evicted: no keep-alive either


def test_settings_resolve_flag_then_env_then_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "TESTERKIT_LIVE_LINGER_SECONDS",
        "TESTERKIT_LIVE_MAX_IN_FLIGHT",
        "TESTERKIT_LIVE_KEEPALIVE_AFTER_SECONDS",
        "TESTERKIT_LIVE_CHUNK_MAX_BYTES",
        "TESTERKIT_LIVE_MAX_WRITES_PER_PUSH",
        "TESTERKIT_LIVE_VECTOR_BUCKET_WIDTH",
    ):
        monkeypatch.delenv(name, raising=False)
    d = LiveSettings.resolve()
    assert (d.linger_seconds, d.max_in_flight, d.keepalive_after_seconds) == (0, 1, 45)
    assert d.vector_bucket_width == 16
    assert LiveSettings.resolve(vector_bucket_width=4).vector_bucket_width == 4
    monkeypatch.setenv("TESTERKIT_LIVE_VECTOR_BUCKET_WIDTH", "8")
    assert LiveSettings.resolve().vector_bucket_width == 8
    assert LiveSettings.resolve(vector_bucket_width=4).vector_bucket_width == 4  # flag wins
    monkeypatch.setenv("TESTERKIT_LIVE_VECTOR_BUCKET_WIDTH", "0")
    assert LiveSettings.resolve().vector_bucket_width == 16  # non-positive falls through
    monkeypatch.delenv("TESTERKIT_LIVE_VECTOR_BUCKET_WIDTH")
    monkeypatch.setenv("TESTERKIT_LIVE_KEEPALIVE_AFTER_SECONDS", "20")
    monkeypatch.setenv("TESTERKIT_LIVE_LINGER_SECONDS", "junk")
    monkeypatch.setenv("TESTERKIT_LIVE_MAX_WRITES_PER_PUSH", "9999")
    e = LiveSettings.resolve()
    assert (
        e.keepalive_after_seconds == 20 and e.linger_seconds == 0 and e.max_writes_per_push == 400
    )
    assert LiveSettings.resolve(keepalive_after_seconds=7).keepalive_after_seconds == 7
    assert LiveSettings.resolve(keepalive_after_seconds=-1).keepalive_after_seconds == 20


def test_the_vector_bucket_width_sets_how_many_chunk_docs_a_sweep_sends() -> None:
    """The setting's effect is visible in the per-push docs: 20 sweep points are 2 chunk
    docs at width 16 and 5 at width 4 (what the summary's ``docs`` total counts)."""
    counts = {}
    for width in (16, 4):
        clock, server = FakeClock(), FakeServer()
        pusher = _pusher(clock, server, settings=LiveSettings(vector_bucket_width=width))
        _feed(pusher, [run_started(), *_sweep(20)])
        pusher.tick()
        docs = [d for p in server.pushes for d in p.upserts]
        counts[width] = {
            d.bucket for d in docs if d.kind == "chunk" and (d.bucket or "").startswith("v")
        }
        assert pusher.stats.docs >= len(docs)
    assert counts[16] == {"v0", "v1"}
    assert counts[4] == {f"v{i}" for i in range(5)}


def test_chunk_settings_split_a_large_change_set() -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server, settings=LiveSettings(max_writes_per_push=2))
    _feed(pusher, [run_started(), *_sweep(4)])
    pusher.tick()
    assert len(server.pushes) > 1
    assert all(len(p.upserts) + len(p.deletes) + (p.header is not None) <= 2 for p in server.pushes)


def test_loop_sleeps_until_an_event_with_no_timer_when_idle() -> None:
    server = FakeServer()
    pusher = LivePusher(server, settings=LiveSettings(min_interval_seconds=0))
    pusher.start()
    try:
        time.sleep(0.3)
        assert server.pushes == []  # idle: nothing sent, thread blocked on the wake event
        for evt in as_dicts([run_started(), *_sweep(1)]):
            pusher.on_event(evt)
        deadline = time.monotonic() + 3
        while not server.pushes and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(server.pushes) == 1  # woken by the event, not by a poll
    finally:
        pusher.stop()


class _FakeEventStore:
    def __init__(self) -> None:
        self.replay: str | None = None
        self.callback: Any = None
        self.unsubscribed = False

    def on_event(self, callback: Any, *, replay: str = "matching", **_: Any) -> Any:
        self.callback, self.replay = callback, replay

        def unsubscribe() -> None:
            self.unsubscribed = True

        return unsubscribe


def test_thread_attaches_with_unmaterialized_replay_and_pushes() -> None:
    server, store = FakeServer(), _FakeEventStore()
    pusher = LivePusher(server, settings=LiveSettings(min_interval_seconds=0))
    pusher.start(lambda: store)  # type: ignore[arg-type,return-value]
    try:
        deadline = time.monotonic() + 5
        while store.callback is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert store.replay == "unmaterialized_runs"
        for evt in as_dicts([run_started(), *_sweep(1)]):
            store.callback(evt)
        while not server.pushes and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.pushes and server.pushes[0].run_id == RID
    finally:
        pusher.stop()
    assert store.unsubscribed


def test_attach_failure_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(forward_cmd, "_LIVE_ATTACH_RETRY_S", 0.01)
    attempts: list[int] = []

    def factory() -> Any:
        attempts.append(1)
        if len(attempts) < 3:
            raise RuntimeError("no events daemon")
        return _FakeEventStore()

    pusher = LivePusher(FakeServer(), settings=LiveSettings(min_interval_seconds=0))
    pusher.start(factory)
    try:
        deadline = time.monotonic() + 5
        while len(attempts) < 3 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(attempts) >= 3
    finally:
        pusher.stop()


# ---------------------------------------------------------------------------
# The HTTP call
# ---------------------------------------------------------------------------


class _Resp(io.BytesIO):
    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


def test_post_live_targets_the_run_route_with_the_station_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def fake_urlopen(req: Any, timeout: float) -> _Resp:
        seen.update(
            url=req.full_url,
            method=req.get_method(),
            headers=dict(req.header_items()),
            body=req.data,
        )
        return _Resp(json.dumps({"watched": True, "extra_field": 1}).encode())

    monkeypatch.setattr(forward_cmd.urllib.request, "urlopen", fake_urlopen)
    push = LivePush(run_id=RID, seq=7)
    resp = _post_live("https://srv.example/", "tok", push, timeout=3.0)
    assert resp.watched is True
    assert seen["url"] == f"https://srv.example/ingest/live/runs/{RID}"
    assert seen["method"] == "POST"
    assert seen["headers"]["Authorization"] == "Bearer tok"
    assert seen["headers"]["Content-type"] == "application/json"
    assert json.loads(seen["body"])["seq"] == 7


def test_post_live_treats_409_as_a_finalized_response(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(req: Any, timeout: float) -> _Resp:
        raise urllib.error.HTTPError(
            req.full_url,
            409,
            "conflict",
            email.message.Message(),
            io.BytesIO(b'{"finalized": true}'),
        )

    monkeypatch.setattr(forward_cmd.urllib.request, "urlopen", fake_urlopen)
    assert _post_live("https://srv", "t", LivePush(run_id=RID, seq=1), timeout=1).finalized

    def server_error(req: Any, timeout: float) -> _Resp:
        raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, io.BytesIO(b""))  # type: ignore[arg-type]

    monkeypatch.setattr(forward_cmd.urllib.request, "urlopen", server_error)
    with pytest.raises(urllib.error.HTTPError) as raised:
        _post_live("https://srv", "t", LivePush(run_id=RID, seq=1), timeout=1)
    raised.value.close()


def test_forward_has_live_flag_default_on() -> None:
    result = CliRunner().invoke(main, ["forward", "--help"])
    assert result.exit_code == 0
    assert "--live / --no-live" in result.output
    param = next(p for p in forward_cmd.forward.params if p.name == "live")
    assert param.default is True
    assert threading.active_count() >= 1


def test_current_step_while_a_marker_sweep_runs_its_next_point() -> None:
    """A marker sweep emits StepStarted/StepEnded per point under one step_path; while
    a point is running the header names that step (seen in the 2026-10-01 recording:
    the banner showed no current step during every sweep)."""
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    events: list[Any] = [run_started()]
    for vi in range(3):
        events += swept_step_events("sweep", 0, vectors=1, t=1 + vi)
    events.append(
        StepStarted(**_step_kwargs("sweep", 0, RUN_ID), vector_index=None, occurred_at=ts(5))
    )
    _feed(pusher, events)
    pusher.tick()
    assert server.pushes[-1].header is not None
    assert server.pushes[-1].header.current_step_path == "sweep"


def test_header_is_sent_when_the_current_step_changes() -> None:
    """D24: no fixed heartbeat, so a step change must send the header (the banner's
    current step). Seen 2026-10-03: the banner lagged ~50 s into a quiet soak step."""
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1, finish=False)])
    pusher.tick()
    assert server.pushes[-1].header is not None
    assert server.pushes[-1].header.current_step_path == "sweep"
    _feed(
        pusher,
        [
            *swept_step_events("sweep", 0, vectors=1, t=1)[-1:],
            *swept_step_events("next", 1, vectors=1, t=2, finish=False)[:1],
        ],
    )
    clock.t = 0.1
    pusher.tick()
    headers = [p.header for p in server.pushes if p.header is not None]
    assert headers[-1].current_step_path == "next"


# --------------------------------------------------------------------------- #
# One DuckDB connection for every run's projection SQL                         #
# --------------------------------------------------------------------------- #


def _open(con: duckdb.DuckDBPyConnection) -> bool:
    try:
        con.execute("SELECT 1").fetchall()
    except duckdb.Error:
        return False
    return True


def test_the_projection_connection_is_shared_and_reopened_after_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock, server = FakeClock(), FakeServer()
    pusher = _pusher(clock, server)
    _feed(pusher, [run_started(), *_sweep(1)])
    pusher.tick()
    first = pusher._con
    assert first is not None and _open(first)
    clock.t = 1.0
    _feed(pusher, _sweep(2)[-3:])
    pusher.tick()
    assert pusher._con is first  # reused, not reconnected per push

    real = LiveRunProjection.refresh
    failures = [True]

    def flaky(self: LiveRunProjection, acc: Any, *, con: Any = None) -> bool:
        if failures:
            failures.pop()
            raise duckdb.Error("boom")
        return real(self, acc, con=con)

    monkeypatch.setattr(LiveRunProjection, "refresh", flaky)
    clock.t = 2.0
    _feed(pusher, _sweep(3)[-3:])
    with pytest.raises(duckdb.Error):
        pusher.tick()
    assert pusher._con is None and not _open(first)  # dropped and closed
    pusher.tick()  # the next pass opens a fresh one and carries on
    assert pusher._con is not None and pusher._con is not first and _open(pusher._con)


def test_the_connection_is_opened_and_closed_on_the_pusher_thread() -> None:
    server = FakeServer()
    pusher = LivePusher(server, settings=LiveSettings(min_interval_seconds=0))
    seen: dict[str, list[str]] = {"open": [], "close": []}
    real_connection, real_drop = pusher._connection, pusher._drop_connection

    def connection() -> duckdb.DuckDBPyConnection:
        if pusher._con is None:
            seen["open"].append(threading.current_thread().name)
        return real_connection()

    def drop() -> None:
        if pusher._con is not None:
            seen["close"].append(threading.current_thread().name)
        real_drop()

    pusher._connection, pusher._drop_connection = connection, drop  # type: ignore[method-assign]
    pusher.start()
    con: duckdb.DuckDBPyConnection | None = None
    try:
        for evt in as_dicts([run_started(), *_sweep(1)]):
            pusher.on_event(evt)
        deadline = time.monotonic() + 3
        while not server.pushes and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.pushes
        con = pusher._con
        assert con is not None and _open(con)
    finally:
        pusher.stop()
    assert pusher._thread is not None
    pusher._thread.join(5)
    assert not pusher._thread.is_alive()
    assert seen == {"open": ["testerkit-live-push"], "close": ["testerkit-live-push"]}
    assert pusher._con is None and con is not None and not _open(con)


def test_a_finalized_run_drop_leaves_the_connection_open_for_other_runs() -> None:
    clock = FakeClock()
    other = UUID("55555555-5555-5555-5555-555555555555")
    pushes: list[LivePush] = []

    def post(push: LivePush) -> LivePushResponse:
        pushes.append(push)
        return LivePushResponse(finalized=push.run_id == RID)

    pusher = _pusher(clock, post)  # type: ignore[arg-type]
    _feed(pusher, [run_started(), *_sweep(1)])
    _feed(
        pusher,
        [
            run_started(other),
            *swept_step_events("sweep", 0, vectors=1, t=1, run_id=other, finish=False),
        ],
    )
    pusher.tick()
    assert {p.run_id for p in pushes} == {RID, str(other)}
    assert RID not in pusher._runs and str(other) in pusher._runs  # the finalized one was dropped
    con = pusher._con
    assert con is not None and _open(con)  # nothing closed it: the other run still uses it
    clock.t = 1.0
    _feed(pusher, [*swept_step_events("sweep", 0, vectors=2, t=2, run_id=other, finish=False)[-3:]])
    pusher.tick()
    assert pusher._con is con and _open(con)
