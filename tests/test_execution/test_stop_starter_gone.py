"""A run ends when whatever started it is gone: the terminal, ``testerkit serve``, any starter.

Real processes: a pseudo-terminal that is closed, a starter that is killed, a server that is
stopped. In each, cleanup asks a question that the test answers from its own process, so a run
that skipped or lost its cleanup cannot pass. Linux only.
"""

from __future__ import annotations

import ctypes
import io
import json
import logging
import os
import select
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.models import LaunchRequest
from testerkit.api.runner import ServerStopping, TestRunner
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import PromptAnswer
from testerkit.execution import dead_output, lifeline
from testerkit.execution.site_runner import SiteRunner
from testerkit.instruments import locks
from testerkit.models.project import ProjectConfig
from testerkit.prompts.relay import offer_answer, open_prompts
from testerkit.pytest_plugin import PROJECT_KEY, hooks
from testerkit.pytest_plugin.hooks import _closing_the_terminal_stops_the_run
from testerkit.pytest_plugin.stop_signals import STOP_SIGNALS_KEY
from tests.test_execution.test_reserve_before_setup import Project

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="tried on Linux only")

_ONE_SITE = """
connections:
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: TP1
"""
_TWO_SITES = _ONE_SITE + "sites: [{name: left}, {name: right}]\n"

_HEADER = "testerkit: closing this terminal stops the run; its cleanup still runs"

# Cleanup prints (the terminal may be gone) and asks a question before it leaves its file.
_ASKS_IN_CLEANUP = """
import os, sys, time
from pathlib import Path

import pytest

from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")
JOB = os.environ.get("JOB", "")


@pytest.fixture
def cleanup():
    yield
    print("cleanup begins", flush=True)
    sys.stderr.write("on stderr too\\n")
    ask(PromptConfig(message="outputs off?", prompt_type="confirm"))
    print("cleanup ends", flush=True)
    Path(f"cleaned{JOB}_{SIDE}.txt").write_text("done")


def test_waits(cleanup):
    Path(f"ready{JOB}_{SIDE}.txt").write_text(str(os.getpid()))
    time.sleep(120)
"""


@pytest.fixture
def project(tmp_path: Path) -> Project:
    found = Project(tmp_path, uuid4().hex[:8])
    found.station({"dmm": found.resource("AAA")})
    found.write("one_site.yaml", _ONE_SITE)
    found.write("two_sites.yaml", _TWO_SITES)
    return found


def _environment(project: Project, **extra: str) -> dict[str, str]:
    """The child's: a person's run (questions are asked), and no xdist variables of this one."""
    kept = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("PYTEST_")  # xdist's, and what makes NiceGUI think it is tested
        and name not in ("CI", "TESTERKIT_USE_AUTO_ANSWERS")
    }
    path = os.pathsep.join([str(project.path), os.environ.get("PYTHONPATH", "")])
    return {**kept, "PYTHONPATH": path, **extra}


def _wait_until(done: Callable[[], Any], what: str, output: Callable[[], str]) -> Any:
    deadline = time.monotonic() + 90
    while not (found := done()):
        assert time.monotonic() < deadline, f"never {what}:\n{output()}"
        time.sleep(0.05)
    return found


def _wait_for_files(project: Project, output: Callable[[], str], *names: str) -> None:
    _wait_until(lambda: all((project.path / n).exists() for n in names), f"saw {names}", output)


def _answer_questions(session_id: str, count: int, output: Callable[[], str]) -> None:
    """Answer *count* open questions of the session, as another process on the project does."""
    store = EventStore.get_shared()
    answered: set[str] = set()

    def answer_what_is_open() -> bool:
        for prompt in open_prompts(store, session_id=session_id):
            if str(prompt.id) not in answered:
                answered.add(str(prompt.id))
                offer_answer(store, prompt, PromptAnswer(confirmed=True))
        return len(answered) >= count

    _wait_until(answer_what_is_open, f"had {count} questions", output)


def _assert_stopped(session_id: str, runs: int, message: str, output: Callable[[], str]) -> None:
    query = RunsQuery()

    def ended() -> list[Any]:
        rows = query.list_for_session(session_id, include_incomplete=True)
        return rows if len(rows) == runs and all(r.outcome for r in rows) else []

    try:
        rows = _wait_until(ended, f"saw {runs} ended runs", output)
    finally:
        query.close()
    found = [(row.outcome, row.message) for row in rows]
    assert found == [("terminated", message)] * runs, f"{found}\n{output()}"


def _own_the_terminal() -> None:
    """In the child, after ``setsid``: the pseudo-terminal on stdin becomes its own."""
    import fcntl
    import termios

    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


class Terminal:
    """A program on a pseudo-terminal of its own, whose output is read while it is open."""

    def __init__(self, command: list[str], cwd: Path, env: dict[str, str]) -> None:
        self.master, slave = os.openpty()
        self.proc = subprocess.Popen(
            command,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=cwd,
            env=env,
            start_new_session=True,
            preexec_fn=_own_the_terminal,
        )
        os.close(slave)
        self._seen = b""
        self._open = True

    @property
    def text(self) -> str:
        while self._open and select.select([self.master], [], [], 0)[0]:
            try:
                data = os.read(self.master, 65536)
            except OSError:
                break
            if not data:
                break
            self._seen += data
        return self._seen.decode(errors="replace")

    def type(self, keys: bytes) -> None:
        os.write(self.master, keys)

    def close(self) -> str:
        """Close the window; what was on it."""
        shown = self.text
        if self._open:
            self._open = False
            os.close(self.master)
        return shown

    def end(self) -> None:
        """For a test that failed: nothing it started is left."""
        self.close()
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc.wait(timeout=10)


def _pytest_command(project: Project, fixture: str, serials: str) -> list[str]:
    return [
        sys.executable, "-m", "pytest", str(project.path / "test_body.py"),
        f"--fixture-definition={project.path / fixture}",
        f"--station-definition={project.path / 'station.yaml'}",
        serials, f"--data-dir={resolve_data_dir()}",
        "-p", "no:cacheprovider", "-p", "no:randomly", "-s",
    ]  # fmt: skip


def test_closing_the_terminal_stops_every_site_and_a_background_job(project: Project) -> None:
    project.write("test_body.py", _ASKS_IN_CLEANUP)
    both, alone = str(uuid4()), str(uuid4())
    job = shlex.join(
        _pytest_command(project, "one_site.yaml", f"--uut-serial-number=SN-{project.tag}-J")
    )
    sites = shlex.join(
        _pytest_command(
            project, "two_sites.yaml", f"--uut-serial-numbers=SN-{project.tag}-0,SN-{project.tag}-1"
        )
    )
    # One terminal: a job in the background (it gets no signal when the terminal closes, so
    # only its own look for the terminal can stop it) and a two-site run in the foreground.
    script = (
        # No terminal on its stdin: pytest's own import of readline would stop it (SIGTTOU).
        f"set -m; JOB=J _TESTERKIT_SESSION_ID={alone} {job} </dev/null & "
        f"while [ ! -e readyJ_x.txt ]; do sleep 0.05; done; "
        f"_TESTERKIT_SESSION_ID={both} exec {sites}"
    )
    window = Terminal(
        ["bash", "--norc", "--noprofile", "-c", script], project.path, _environment(project)
    )
    try:
        _wait_for_files(project, lambda: window.text, "readyJ_x.txt", "ready_0.txt", "ready_1.txt")
        shown = window.close()
        # The foreground run says so, and the background job before it: each once.
        assert shown.count(_HEADER) == 2, shown
        _answer_questions(both, 2, lambda: shown)
        _answer_questions(alone, 1, lambda: shown)
        assert window.proc.wait(timeout=60) == 2, shown
        _wait_for_files(project, lambda: shown, "cleaned_0.txt", "cleaned_1.txt", "cleanedJ_x.txt")
        _assert_stopped(both, 2, lifeline.STOPPED_TERMINAL_CLOSED, lambda: shown)
        _assert_stopped(alone, 1, lifeline.STOPPED_TERMINAL_CLOSED, lambda: shown)
    finally:
        window.end()
        _end_runs(project)


# Back-to-back calls into a library that starts its wait again on EINTR, as a vendor's may: a
# stop sent again and again at a fixed short gap would never let one end.
_WAITS_IN_A_VENDOR_CALL = _ASKS_IN_CLEANUP.replace(
    "    time.sleep(120)",
    """    import ctypes, subprocess

    Path("vendor.c").write_text(
        "#include <errno.h>\\n#include <poll.h>\\n"
        "void wait_ms(int ms) { while (poll(0, 0, ms) < 0 && errno == EINTR) {} }\\n"
    )
    subprocess.run(["cc", "-shared", "-fPIC", "-o", "vendor.so", "vendor.c"], check=True)
    vendor = ctypes.CDLL(str(Path("vendor.so").resolve()))
    while True:
        vendor.wait_ms(1000)""",
)

# What ``testerkit serve`` does to start a run, and a forked child of it that stays behind.
_STARTER = """
import asyncio, os, signal
from pathlib import Path

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import TestRunner


async def main():
    here = Path.cwd()
    request = LaunchRequest(
        test_path="test_body.py",
        uut_serial_number=os.environ["SERIAL"],
        station_definition=str(here / "station.yaml"),
        fixture_definition=str(here / "one_site.yaml"),
    )
    launched = await TestRunner().start(request, here)
    Path("session.txt").write_text(launched.run_id)
    while not Path("ready_x.txt").exists():
        await asyncio.sleep(0.05)
    child = os.fork()
    if child == 0:
        signal.pause()
        os._exit(0)
    # Whole or not there: the test kills this process as soon as it sees the file.
    Path("fork.tmp").write_text(str(child))
    Path("fork.tmp").rename("fork.pid")
    await asyncio.sleep(3600)


asyncio.run(main())
"""


def _end_runs(project: Project) -> None:
    """For a test that failed: a run it started may wait for its answer for ever."""
    for ready in project.path.glob("ready*.txt"):
        try:
            pid = int(ready.read_text())
            if Path(f"/proc/{pid}/cwd").resolve() == project.path.resolve():
                os.kill(pid, signal.SIGKILL)
        except (OSError, ValueError):  # it has ended
            pass


def _launched_project(project: Project) -> None:
    project.write("test_body.py", _ASKS_IN_CLEANUP)
    project.write("testerkit.yaml", f"name: stops\ndata_dir: {resolve_data_dir()}\n")


def test_a_run_whose_starter_is_killed_cleans_up(project: Project) -> None:
    _launched_project(project)
    if shutil.which("cc"):  # without a compiler the run waits in Python instead
        project.write("test_body.py", _WAITS_IN_A_VENDOR_CALL)
    project.write("starter.py", _STARTER)
    out = project.path / "out.txt"
    with out.open("w") as handle:
        starter = subprocess.Popen(
            [sys.executable, "starter.py"],
            cwd=project.path,
            env=_environment(project, SERIAL=f"SN-{project.tag}-0"),
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
    try:
        _wait_for_files(project, out.read_text, "fork.pid", "session.txt")
        session_id = (project.path / "session.txt").read_text()
        starter.kill()  # kill -9: it says nothing to anyone
        starter.wait(timeout=10)
        _answer_questions(session_id, 1, out.read_text)
        _wait_for_files(project, out.read_text, "cleaned_x.txt")
        _assert_stopped(session_id, 1, lifeline.STOPPED_SERVE_ENDED, out.read_text)
    finally:
        if starter.poll() is None:
            starter.kill()
        if (project.path / "fork.pid").exists():
            os.kill(int((project.path / "fork.pid").read_text()), signal.SIGKILL)
        _end_runs(project)


def _call(url: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    request = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310 - this machine
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as exc:
        with exc:
            return exc.code, json.load(exc)


def test_serve_as_the_terminals_program_waits_for_its_run_on_ctrl_c(project: Project) -> None:
    _launched_project(project)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    api = f"http://127.0.0.1:{port}/api"
    serve = Terminal(
        [sys.executable, "-c", "from testerkit.cli import main; main()", "serve",
         f"--port={port}"],
        project.path,
        _environment(project),
    )  # fmt: skip
    try:

        def up() -> bool:
            _ = serve.text  # keep the terminal read
            assert serve.proc.poll() is None, serve.text
            try:
                return _call(f"{api}/prompts")[0] == 200
            except OSError:
                return False

        _wait_until(up, "served", lambda: serve.text)
        launch = {
            "test_path": "test_body.py",
            "uut_serial_number": f"SN-{project.tag}-0",
            "station_definition": str(project.path / "station.yaml"),
            "fixture_definition": str(project.path / "one_site.yaml"),
        }
        status, launched = _call(f"{api}/runs", launch)
        assert status == 200, launched
        session_id = launched["run_id"]
        _wait_for_files(project, lambda: serve.text, "ready_x.txt")

        serve.type(b"\x03")  # Ctrl-C
        questions = _wait_until(
            lambda: _call(f"{api}/prompts?session_id={session_id}")[1]["prompts"],
            "was asked in cleanup",
            lambda: serve.text,
        )
        serve.type(b"\x03")  # again: it skips nothing
        _wait_until(
            lambda: serve.text.count("waiting for cleanup") >= 2,
            "said it waits",
            lambda: serve.text,
        )
        status, refused = _call(f"{api}/runs", launch)
        assert status == 503, refused
        assert serve.proc.poll() is None, serve.text
        status, answer = _call(f"{api}/prompts/{questions[0]['id']}/answer", {"confirmed": True})
        assert status == 200, answer

        def ended() -> bool:
            _ = serve.text  # keep the terminal read
            return serve.proc.poll() is not None

        _wait_until(ended, "ended", lambda: serve.text)
        assert (project.path / "cleaned_x.txt").exists(), serve.text
        assert "stopping serve stops its runs" in serve.text, serve.text
        _assert_stopped(session_id, 1, lifeline.STOPPED_BY_CTRL_C, lambda: serve.text)
    finally:
        serve.end()
        _end_runs(project)


# -- without a process ---------------------------------------------------------------------------


@pytest.mark.parametrize("fails", ["on_chars", "on_output"])
def test_a_site_is_read_to_its_end_when_showing_its_output_fails(
    fails: str, caplog: pytest.LogCaptureFixture
) -> None:
    read, write = os.pipe()
    os.write(write, b"one\ntwo\n")
    os.close(write)
    proc = SimpleNamespace(
        stdout=io.TextIOWrapper(os.fdopen(read, "rb"), encoding="utf-8"),
        poll=lambda: 0,
        wait=lambda: 0,
        returncode=0,
    )
    result = SimpleNamespace(site_index=0, output_lines=[], partial_line="")

    def dead(*_: object) -> None:
        raise BrokenPipeError

    with caplog.at_level(logging.WARNING):
        SiteRunner._monitor_site(proc, result, **{fails: dead})  # type: ignore[arg-type]
    assert result.output_lines == ["one", "two"]
    assert result.outcome == "passed"  # type: ignore[attr-defined]


def test_a_lifeline_carries_stop_and_now_and_ends_when_closed() -> None:
    pipe = lifeline.Lifeline()
    read = os.dup(pipe.child_stdin)
    pipe.spawned()
    pipe.stop("stopped with Ctrl-C")
    pipe.now("")
    assert os.read(read, 1024) == b"stop stopped with Ctrl-C\nnow \n"
    pipe.close()
    assert os.read(read, 1024) == b""  # the end: the starter is gone
    os.close(read)


async def test_a_server_that_is_stopping_starts_no_run(tmp_path: Path) -> None:
    runner = TestRunner()
    runner.stop_all(lifeline.STOPPED_SERVE_ENDED)
    with pytest.raises(ServerStopping):
        await runner.start(LaunchRequest(), tmp_path)


@pytest.mark.parametrize(
    "case", ["a_terminal", "a_pipe", "collect_only", "launched", "site", "xdist", "nohup"]
)
def test_where_the_line_at_the_start_is_said(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    monkeypatch.setattr(hooks, "stdout_was_terminal", lambda: case != "a_pipe")
    monkeypatch.setattr(lifeline, "starter", lambda: "serve" if case == "launched" else None)
    monkeypatch.setattr(hooks, "is_worker_mode", lambda: case == "site")
    handler = signal.SIG_IGN if case == "nohup" else signal.SIG_DFL
    monkeypatch.setattr(hooks.signal, "getsignal", lambda signum: handler)
    config = SimpleNamespace(option=SimpleNamespace(collectonly=case == "collect_only"))
    if case == "xdist":
        config.workerinput = {}
    assert _closing_the_terminal_stops_the_run(config) is (case == "a_terminal")


def test_a_stop_sent_as_the_main_thread_enters_a_blocking_call_is_not_lost() -> None:
    @lifeline.takes_stops
    def stopped(signum: int, frame: Any) -> None:  # noqa: ARG001
        lifeline.handled()
        raise InterruptedError

    previous = signal.signal(signal.SIGTERM, stopped)
    read, write = os.pipe()

    def watcher() -> None:
        os.read(read, 1)
        lifeline.deliver(signal.SIGTERM)

    thread = threading.Thread(target=watcher)
    try:
        thread.start()
        started = time.monotonic()
        with pytest.raises(InterruptedError):
            os.write(write, b"x")
            # Holds the GIL, so the watcher sends as this thread lets go of it to sleep.
            ctypes.PyDLL(None).poll(None, 0, 300)
            time.sleep(5)
        assert time.monotonic() - started < 3
    finally:
        thread.join()
        signal.signal(signal.SIGTERM, previous)
        os.close(read)
        os.close(write)


def test_a_stop_before_the_handlers_are_there_is_taken_as_they_are_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A starter that goes while pytest loads: the first question would wait for ever."""
    monkeypatch.setattr(lifeline, "_requested", lifeline.STOPPED_SERVE_ENDED)
    monkeypatch.setattr(lifeline, "starter", lambda: lifeline.SERVE)
    config = SimpleNamespace(stash=pytest.Stash(), pluginmanager=mock.Mock())
    config.pluginmanager.hasplugin.return_value = False
    config.stash[PROJECT_KEY] = ProjectConfig(name="stops")
    session = SimpleNamespace(stash=pytest.Stash(), config=config)
    try:
        with pytest.raises(KeyboardInterrupt):
            hooks._install_termination_handler(session)  # type: ignore[arg-type]
    finally:
        session.stash[STOP_SIGNALS_KEY].release()


def test_a_hang_up_is_held_while_a_lock_is_taken() -> None:
    got: list[int] = []
    previous = signal.signal(signal.SIGHUP, lambda signum, frame: got.append(signum))
    try:
        with locks._stops_held():
            signal.raise_signal(signal.SIGHUP)
            assert got == []
        assert got == [signal.SIGHUP]
    finally:
        signal.signal(signal.SIGHUP, previous)


def test_a_print_into_a_pipe_whose_reader_has_gone_does_not_raise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read, write = os.pipe()
    info = os.fstat(write)
    monkeypatch.setitem(dead_output._streams, (info.st_dev, info.st_ino), False)
    with open(write, "w") as stream:
        dead_output.tolerate(stream)
        os.close(read)
        print("switching off", file=stream, flush=True)
        print("off", file=stream, flush=True)
