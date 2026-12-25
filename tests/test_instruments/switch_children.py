"""Child-process helpers for the switch-protection tests.

Spawned children (``multiprocessing`` spawn context) build a
:class:`RouteManager` over a fake switch that appends every driver call, with
begin/end timestamps, to a shared log file. A child signals progress through
marker files so the parent never races on timing. Resource names are made
unique per test by the caller (``f"FAKE::{uuid4().hex}::INSTR"``); nothing
moves ``TESTERKIT_HOME``.
"""

from __future__ import annotations

import contextvars
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from testerkit.execution._state import push_current_step, set_current_site_name
from testerkit.instruments.route_manager import RouteManager
from testerkit.models.test_config import FixtureConnection, SwitchRoute


class LoggedSwitch:
    """A SwitchDriver that appends one JSON line per call to *log_path*.

    Each call sleeps *delay* seconds between ``begin`` and ``end`` so two
    processes that command the switch at once show overlapping intervals.
    """

    def __init__(self, log_path: str, delay: float = 0.0) -> None:
        self._log_path = log_path
        self._delay = delay

    def _record(self, call: str, channels: list[str] | None) -> None:
        begin = time.time()
        time.sleep(self._delay)
        line = json.dumps(
            {
                "pid": os.getpid(),
                "call": call,
                "channels": channels,
                "begin": begin,
                "end": time.time(),
            }
        )
        with open(self._log_path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def close_channels(self, channels: list[str]) -> None:
        self._record("close_channels", list(channels))

    def open_channels(self, channels: list[str]) -> None:
        self._record("open_channels", list(channels))

    def open_all(self) -> None:
        self._record("open_all", None)


class StubDmm:
    """The routed (non-switch) instrument: no switch methods."""


@dataclass
class ChildSpec:
    """What one child process does: close a route, optionally hold it, report."""

    switch_role: str
    log_path: str
    result_path: str
    resource_name: str = ""  # the switch's address; empty = a mocked switch (takes no keys)
    station_definition: str = "bench_07"
    site: str = ""
    step_name: str = ""
    fixture_id: str = "buck_mux"
    connection: str = "rail"
    channels: list[str] = field(default_factory=lambda: ["101"])
    instrument_role: str = "dmm"
    lock_timeout: float = 5.0
    delay: float = 0.0
    go_path: str = ""  # when set, wait for this file before activating
    armed_path: str = ""  # created just before waiting for ``go_path``
    ready_path: str = ""  # created once the route is closed
    release_path: str = ""  # when set, hold the route until this file exists
    deactivate_all_first: bool = False  # close, then run the test teardown, then wait


def wait_for(path: str | Path, timeout: float = 20.0) -> None:
    """Block until *path* exists; ``TimeoutError`` otherwise."""
    deadline = time.monotonic() + timeout
    while not Path(path).exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"{path} never appeared")
        time.sleep(0.01)


def go_when_armed(go_path: str, *specs: ChildSpec) -> None:
    """Start every waiting child at once: write *go_path* after all have armed."""
    for spec in specs:
        wait_for(spec.armed_path)
    Path(go_path).write_text("go", encoding="utf-8")


def _manager(spec: ChildSpec) -> RouteManager:
    connections = {
        spec.connection: FixtureConnection(
            name=spec.connection,
            instrument_role=spec.instrument_role,
            instrument_channel="1",
            uut_pin="P1",
            route=SwitchRoute(switch_role=spec.switch_role, channels=spec.channels),
        )
    }
    instruments: dict[str, Any] = {
        spec.instrument_role: StubDmm(),
        spec.switch_role: LoggedSwitch(spec.log_path, spec.delay),
    }
    return RouteManager(
        connections=connections,
        instruments=instruments,
        station_definition=spec.station_definition,
        lock_timeout=spec.lock_timeout,
        switch_resource_names={spec.switch_role: spec.resource_name} if spec.resource_name else {},
        fixture_id=spec.fixture_id,
    )


def route_child(spec: ChildSpec) -> None:
    """Child entry point: close the route, report, hold if asked, tear down."""
    result: dict[str, Any] = {"pid": os.getpid()}
    set_current_site_name(spec.site or None)
    if spec.step_name:
        push_current_step(SimpleNamespace(name=spec.step_name))
    manager = _manager(spec)
    try:
        if spec.go_path:
            if spec.armed_path:
                Path(spec.armed_path).write_text("armed", encoding="utf-8")
            wait_for(spec.go_path)
        manager.activate(spec.connection)
        result["error"] = None
    except Exception as exc:
        result["error"] = type(exc).__name__
        result["message"] = str(exc)
    # Put in place whole: the parent reads the file as soon as it exists.
    written = Path(f"{spec.result_path}.part")
    written.write_text(json.dumps(result), encoding="utf-8")
    written.replace(spec.result_path)
    if result["error"] is None:
        if spec.deactivate_all_first:
            manager.deactivate_all()
        if spec.ready_path:
            Path(spec.ready_path).write_text("ready", encoding="utf-8")
        if spec.release_path:
            wait_for(spec.release_path)
        manager.deactivate_all()
    elif spec.ready_path:
        Path(spec.ready_path).write_text("failed", encoding="utf-8")


def _work(pipe: Any) -> None:
    """A worker: runs one spec at a time with this job's lock directory, until told to stop."""
    while (job := pipe.recv()) is not None:
        home, spec = job
        if home is None:
            os.environ.pop("TESTERKIT_HOME", None)
        else:
            os.environ["TESTERKIT_HOME"] = home
        try:
            contextvars.copy_context().run(route_child, spec)  # a step pushed stays in the job
            pipe.send("ok")
        except BaseException as exc:
            pipe.send(f"{type(exc).__name__}: {exc}")


class Job:
    """One spec running in a worker; what a test does with a process it started."""

    def __init__(self, worker: _Worker) -> None:
        self._worker = worker
        self.exitcode: int | None = None

    def join(self, timeout: float | None = None) -> None:
        if self.exitcode is not None or not self._worker.alive:
            return
        if self._worker.pipe.poll(timeout):
            self.exitcode = 0 if self._worker.pipe.recv() == "ok" else 1
            self._worker.busy = False

    def kill(self) -> None:
        self._worker.process.kill()
        self._worker.process.join(30)
        self._worker.alive = False
        self.exitcode = -9


class _Worker:
    def __init__(self, context: Any) -> None:
        self.pipe, child_end = context.Pipe()
        self.process = context.Process(target=_work, args=(child_end,))
        self.process.start()
        self.busy = False
        self.alive = True


class Workers:
    """The module's child processes: a spec goes to an idle one; a new one starts only when all
    are busy or were killed, so a module starts as many as it runs at once.
    A test that needs a process to die kills its worker."""

    def __init__(self, context: Any) -> None:
        self._context = context
        self._workers: list[_Worker] = []

    def start(self, spec: ChildSpec) -> Job:
        idle = next((w for w in self._workers if w.alive and not w.busy), None)
        if idle is None:
            idle = _Worker(self._context)
            self._workers.append(idle)
        idle.busy = True
        idle.pipe.send((os.environ.get("TESTERKIT_HOME"), spec))
        return Job(idle)

    def stop(self) -> None:
        for worker in self._workers:
            if worker.alive:
                worker.pipe.send(None)
                worker.process.join(30)


_current: Workers | None = None


def use(workers: Workers | None) -> None:
    global _current
    _current = workers


def start(spec: ChildSpec) -> Job:
    """Run *spec* in one of the module's worker processes (see :class:`Workers`)."""
    assert _current is not None, "the test module has no workers fixture"
    return _current.start(spec)


def read_result(spec: ChildSpec) -> dict[str, Any]:
    """The child's result record (waits for it)."""
    wait_for(spec.result_path)
    return json.loads(Path(spec.result_path).read_text(encoding="utf-8"))


def read_log(log_path: str) -> list[dict[str, Any]]:
    """Every driver call logged so far, in file order."""
    path = Path(log_path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
