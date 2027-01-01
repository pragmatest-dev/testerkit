"""Stopping a multi-site run waits for every site's cleanup.

Real orchestrator and site processes. The first stop (Ctrl-C, SIGTERM) reaches every site at
once and the run waits without a limit, however often it is pressed again. Ctrl-\\ (SIGQUIT) is
the other action: it ends the run now, without the rest of its cleanup. Each scenario is a
project in a temp dir with a fake driver; runs go to the project data dir under unique
serials and a unique session id (never a temp data dir).
"""

from __future__ import annotations

import contextlib
import os
import pty
import selectors
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.models import UUT
from testerkit.execution import lifeline, site_runner
from testerkit.execution.site_runner import SiteRunner
from testerkit.execution.sites import ResolvedSite
from testerkit.models.data_options import resolve_orphan_timeout
from testerkit.pytest_plugin.helpers import is_xdist_worker_of_launched_session
from tests.test_execution.test_reserve_before_setup import _DRIVERS, Project

HOLD = """

def _hold(self, seconds):
    import time

    time.sleep(seconds)
    return "held"


Instrument.hold = _hold
"""

_FIXTURE = """
connections:
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: TP1
sites: [{name: left}, {name: right}]
"""

# A function fixture whose teardown outlasts the old 5 s grace; the test body waits to be stopped.
_SLOW_TEARDOWN = """
import os, time
from pathlib import Path

import pytest

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


@pytest.fixture
def slow_cleanup():
    yield
    Path(f"teardown_{{SIDE}}.txt").write_text("begun")
    time.sleep({seconds})
    Path(f"cleaned_{{SIDE}}.txt").write_text("done")


def test_waits_for_stop(slow_cleanup):
    Path(f"ready_{{SIDE}}.txt").write_text("x")
    time.sleep(120)
"""

# The first test runs a tool that dies of the same Ctrl-C; the second must never start.
_TOOL_THEN_NEXT = """
import os, subprocess, sys, time
from pathlib import Path

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


def test_tool():
    tool = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    Path(f"tool_{SIDE}.pid").write_text(f"{os.getpid()} {tool.pid}")
    Path(f"ready_{SIDE}.txt").write_text("x")
    if tool.wait():  # what subprocess.run(check=True) raises
        raise subprocess.CalledProcessError(tool.returncode, "tool")


def test_next():
    Path(f"next_started_{SIDE}.txt").write_text("x")
"""

# The test leaves a process that holds the run's output open and is in its own session, so a
# stop of the run does not reach it. It is run with -s, which lets the process share the pipe.
_LEAVES_PIPE_HOLDER = """
import os, subprocess, time
from pathlib import Path

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


def test_leaves_a_process():
    holder = subprocess.Popen(["sleep", "300"], start_new_session=True)
    Path(f"holder_{SIDE}.pid").write_text(str(holder.pid))
    Path(f"ready_{SIDE}.txt").write_text("x")
    time.sleep(120)
"""

# Each site has its own instrument; its disconnect leaves a file.
_PER_SITE_FIXTURE = """
connections:
  vout:
    instrument_role: dmm_left
    instrument_channel: "1"
    uut_pin: TP1
sites:
  - name: left
  - name: right
    connections:
      vout:
        instrument_role: dmm_right
"""
_MARK_DISCONNECT = """

def _disconnect(self):
    with open("disc_" + self.resource.split("::")[0] + ".txt", "w") as handle:
        handle.write("x")


Instrument.disconnect = _disconnect
"""
_ENDED_BY_QUIT = """
import os, time
from pathlib import Path

import pytest

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


@pytest.fixture
def slow_cleanup():
    yield
    Path(f"teardown_{SIDE}.txt").write_text("begun")
    time.sleep(60)
    Path(f"cleaned_{SIDE}.txt").write_text("done")


def test_waits_for_stop(slow_cleanup, request):
    request.getfixturevalue("dmm_left" if SIDE == "0" else "dmm_right")
    Path(f"ready_{SIDE}.txt").write_text("x")
    time.sleep(120)
"""

_SINGLE_FIXTURE = """
connections:
  vout:
    instrument_role: dmm_left
    instrument_channel: "1"
    uut_pin: TP1
"""
_BLOCKS = {
    "sleep": "time.sleep(120)",
    "socket": "a, b = socket.socketpair(); a.recv(10)",
    "subprocess": "subprocess.run("
    "[sys.executable, '-c', 'import time; time.sleep(120)'], check=True)",
}
_SINGLE_RUN = """
import socket, subprocess, sys, time
from pathlib import Path

import pytest


@pytest.fixture
def slow_cleanup():
    yield
    Path("teardown.txt").write_text("begun")
    time.sleep(60)
    Path("cleaned.txt").write_text("done")


def test_blocked(slow_cleanup, dmm_left):
    Path("ready.txt").write_text("x")
    {block}
"""

# The body shuts the stop signal out, as a site that ignores the first stop would.
_IGNORES_STOP = """
import os, signal, time
from pathlib import Path

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


def test_ignores_stop(request):
    request.getfixturevalue("dmm_left" if SIDE == "0" else "dmm_right")
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    Path(f"ready_{SIDE}.txt").write_text("x")
    time.sleep(120)
"""

# Both sites use the shared instrument in turn; the one that holds it is stopped while its
# driver call is still running, and its teardown then reads the instrument again under the
# lease it holds.
_SHARED_TEARDOWN = """
import os, time
from pathlib import Path

import pytest

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


@pytest.fixture
def read_back(dmm):
    yield
    assert dmm.read() == 1.0
    time.sleep(2)  # the other site keeps waiting for the instrument meanwhile
    Path(f"read_back_{SIDE}.txt").write_text("done")


def test_hold(dmm, read_back):
    Path(f"holding_{SIDE}.txt").write_text("x")
    dmm.hold(3)
    time.sleep(120)
"""


@dataclass
class Launched:
    proc: subprocess.Popen[bytes]
    project: Project
    session_id: str
    started: float
    sites: int = 2

    @property
    def text(self) -> str:
        return (self.project.path / "out.txt").read_text()

    def wait_for(self, *names: str, timeout: float = 90.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if all((self.project.path / name).exists() for name in names):
                return
            assert self.proc.poll() is None, f"the run ended early:\n{self.text}"
            time.sleep(0.05)
        pytest.fail(f"never saw {names}:\n{self.text}")

    def stop(self, sig: int, *, group: bool = False) -> None:
        """Deliver *sig* to the orchestrator, or to its whole process group (a terminal's
        Ctrl-C reaches the orchestrator and every site)."""
        if group:
            os.killpg(self.proc.pid, sig)
        else:
            os.kill(self.proc.pid, sig)

    def finish(self, timeout: float = 60.0) -> int:
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait(timeout=10)
            pytest.fail(f"the run did not end within {timeout} s:\n{self.text}")

    def outcomes(self) -> dict[str, str]:
        deadline = time.monotonic() + 15
        query = RunsQuery()
        try:
            while True:
                runs = query.list_for_session(self.session_id, include_incomplete=True)
                done = len(runs) >= self.sites and all(r.outcome is not None for r in runs)
                if done or time.monotonic() > deadline:
                    return {str(r.uut_serial_number): str(r.outcome) for r in runs}
                time.sleep(0.2)
        finally:
            query.close()


@pytest.fixture
def project(tmp_path: Path) -> Project:
    found = Project(tmp_path, uuid4().hex[:8])
    found.station({"dmm": found.resource("AAA")})
    found.write("fixture.yaml", _FIXTURE)
    return found


def _ignore_quit() -> None:
    signal.signal(signal.SIGQUIT, signal.SIG_IGN)


@pytest.fixture
def per_site(project: Project) -> Project:
    """Each site has an instrument of its own, whose disconnect leaves a file."""
    project.station({"dmm_left": project.resource("LLL"), "dmm_right": project.resource("RRR")})
    project.write("fakedrv.py", _DRIVERS + _MARK_DISCONNECT)
    project.write("fixture.yaml", _PER_SITE_FIXTURE)
    return project


def _launch(
    project: Project,
    body: str,
    *extra: str,
    single: bool = False,
    quit_ignored: bool = False,
    launcher: tuple[str, ...] = ("-m", "pytest"),
    verbose: bool = True,
) -> Launched:
    project.write("test_body.py", body)
    session_id = str(uuid4())
    out = open(project.path / "out.txt", "w")  # noqa: SIM115
    python_path = os.pathsep.join([str(project.path), os.environ.get("PYTHONPATH", "")])
    proc = subprocess.Popen(
        [
            sys.executable, *launcher, str(project.path / "test_body.py"),
            "-v" if verbose else "-q",
            f"--fixture-definition={project.path / 'fixture.yaml'}",
            f"--station-definition={project.path / 'station.yaml'}",
            f"--uut-serial-number=SN-{project.tag}-0" if single
            else f"--uut-serial-numbers=SN-{project.tag}-0,SN-{project.tag}-1",
            f"--data-dir={resolve_data_dir()}",
            "-p", "no:cacheprovider", "-p", "no:randomly", *extra,
        ],
        stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=project.path,
        env={
            **{k: v for k, v in os.environ.items() if not k.startswith("PYTEST_XDIST_")},
            "PYTHONPATH": python_path,
            "_TESTERKIT_SESSION_ID": session_id,
        },  # no xdist variables of the suite's own worker: the run starts its own workers
        start_new_session=True,  # its own process group, so a group signal reaches only this run
        # a background job of a script inherits SIGQUIT as ignored
        preexec_fn=_ignore_quit if quit_ignored else None,
    )  # fmt: skip
    out.close()  # the run has its own handle
    return Launched(proc, project, session_id, time.monotonic(), 1 if single else 2)


def _slow(project: Project, seconds: int = 8) -> Launched:
    return _launch(project, _SLOW_TEARDOWN.format(seconds=seconds))


def _signal_self_when(said: threading.Semaphore, sig: int, times: int = 1) -> threading.Thread:
    """Send this process *sig*, once each time a site has spoken (a release of *said*). The
    runner's handlers are in place before it starts a site, so what a site says shows they are;
    a signal sent sooner would end the test worker."""

    def send() -> None:
        for _ in range(times):
            if not said.acquire(timeout=60):
                return  # no site: nothing here would take the signal
            os.kill(os.getpid(), sig)

    thread = threading.Thread(target=send, daemon=True)
    thread.start()
    return thread


def test_no_stop_is_sent_before_a_site_has_spoken() -> None:
    got: list[int] = []
    previous = signal.signal(signal.SIGTERM, lambda signum, frame: got.append(signum))
    try:
        said = threading.Semaphore(0)
        sender = _signal_self_when(said, signal.SIGTERM)
        sender.join(timeout=0.2)
        assert sender.is_alive() and not got
        said.release()
        sender.join(timeout=10)
        assert got == [signal.SIGTERM]
    finally:
        signal.signal(signal.SIGTERM, previous)


def _assert_terminated(run: Launched) -> None:
    assert set(run.outcomes().values()) == {"terminated"}, run.text
    assert len(run.outcomes()) == 2, run.text


def _assert_aborted(run: Launched) -> None:
    """Every run ended as aborted, every instrument was disconnected, nothing is left."""
    assert set(run.outcomes().values()) == {"aborted"}, run.text
    assert len(run.outcomes()) == run.sites, run.text
    for resource in ("LLL", "RRR")[: run.sites]:
        assert (run.project.path / f"disc_{resource}-{run.project.tag}.txt").exists(), run.text
    marker = str(run.project.path)
    deadline = time.monotonic() + 10
    while True:
        left = [
            pid
            for pid in filter(str.isdigit, os.listdir("/proc"))
            if int(pid) != os.getpid() and _command_line(pid).count(marker)
        ]
        if not left or time.monotonic() > deadline:
            break
        time.sleep(0.2)
    assert not left, f"processes left running: {left}\n{run.text}"


def _command_line(pid: str) -> str:
    try:
        return (
            Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        )
    except OSError:
        return ""


class TestFirstStopWaits:
    def test_a_teardown_longer_than_the_old_grace_finishes_on_every_site(
        self, project: Project
    ) -> None:
        run = _slow(project)
        run.wait_for("ready_0.txt", "ready_1.txt")
        # one Ctrl-C: the orchestrator and both sites get it, once each (SIGTERM: below)
        run.stop(signal.SIGINT, group=True)
        code = run.finish()
        assert (project.path / "cleaned_0.txt").exists(), run.text
        assert (project.path / "cleaned_1.txt").exists(), run.text
        assert code == 2, run.text
        # the waiting site never began a run, so only the stopped site's run is recorded
        assert set(run.outcomes().values()) == {"terminated"}, run.text

    def test_it_says_what_each_site_is_doing_and_how_to_end_the_run(self, project: Project) -> None:
        run = _launch(project, _SLOW_TEARDOWN.format(seconds=8), verbose=False)
        run.wait_for("ready_0.txt", "ready_1.txt")
        run.stop(signal.SIGTERM)  # one SIGTERM, to the orchestrator alone
        code = run.finish()
        assert (project.path / "cleaned_0.txt").exists(), run.text
        assert (project.path / "cleaned_1.txt").exists(), run.text
        assert code == 2, run.text
        assert set(run.outcomes().values()) == {"terminated"}, run.text
        text = run.text
        assert text.count("Waiting for cleanup") >= 1, text
        assert "Ctrl-\\" in text, text
        after = text.split("Waiting for cleanup", 1)[1]
        assert "test_waits_for_stop" in after, text
        named = [
            x
            for x in after.splitlines()
            if "site " in x and "test_body.py::test_waits_for_stop" in x
        ]
        assert len(named) >= 2, text  # one line per site, naming its test, without -v

    def test_a_site_stopped_in_a_shared_instrument_call_still_uses_it_for_its_teardown(
        self, project: Project
    ) -> None:
        project.write("fakedrv.py", _DRIVERS + HOLD)
        run = _launch(project, _SHARED_TEARDOWN)
        deadline = time.monotonic() + 90
        while not any((project.path / f"holding_{i}.txt").exists() for i in (0, 1)):
            assert time.monotonic() < deadline, run.text
            time.sleep(0.02)
        time.sleep(1)  # inside the driver call, the other site waiting for the instrument
        run.stop(signal.SIGTERM)
        code = run.finish()
        # The site stopped inside the shared-instrument call holds the step's reservation; its
        # teardown calls the instrument again (read_back is written only once that read returned
        # the right value). The other site waits for the reservation, so it has no teardown.
        holder = [i for i in (0, 1) if (project.path / f"holding_{i}.txt").exists()]
        assert len(holder) == 1, run.text
        assert (project.path / f"read_back_{holder[0]}.txt").exists(), run.text
        assert not (project.path / f"read_back_{1 - holder[0]}.txt").exists(), run.text
        assert code == 2, run.text
        # the waiting site never began a run, so only the stopped site's run is recorded
        assert set(run.outcomes().values()) == {"terminated"}, run.text


class TestFurtherStopsOnlyReportStatus:
    @pytest.mark.parametrize("how", ["sigterm", "ctrl_c"])
    def test_pressing_stop_again_and_again_never_skips_cleanup(
        self, project: Project, how: str
    ) -> None:
        run = _slow(project, seconds=8)
        run.wait_for("ready_0.txt", "ready_1.txt")
        sig = signal.SIGTERM if how == "sigterm" else signal.SIGINT
        for _ in range(10):  # the run looks frozen: the operator keeps pressing
            run.stop(sig, group=how == "ctrl_c")
            time.sleep(0.15)
        code = run.finish()
        assert code == 2, run.text
        assert (project.path / "cleaned_0.txt").exists(), run.text
        assert (project.path / "cleaned_1.txt").exists(), run.text
        _assert_terminated(run)
        assert run.text.count("Waiting for cleanup") >= 2, run.text  # each press said it again


class TestQuitEndsTheRun:
    """Ctrl-\\ ends the run now: instruments disconnected, run aborted, cleanup skipped."""

    @pytest.mark.parametrize("when", ["in_the_step", "in_teardown", "after_ctrl_c"])
    def test_every_site_ends_aborted_within_the_grace(self, per_site: Project, when: str) -> None:
        run = _launch(per_site, _ENDED_BY_QUIT)
        run.wait_for("ready_0.txt", "ready_1.txt")
        if when != "in_the_step":
            run.stop(signal.SIGINT, group=True)  # the step ends and the 60 s teardown starts
            run.wait_for("teardown_0.txt", "teardown_1.txt")
            assert run.proc.poll() is None, run.text
        started = time.monotonic()
        run.stop(signal.SIGQUIT, group=True)  # what Ctrl-\\ in the terminal does
        code = run.finish(timeout=30)
        assert time.monotonic() - started < 20, run.text
        assert code == 2, run.text
        assert not (per_site.path / "cleaned_0.txt").exists(), run.text
        assert not (per_site.path / "cleaned_1.txt").exists(), run.text
        _assert_aborted(run)

    def test_a_quit_sent_only_to_the_orchestrator_reaches_the_sites(
        self, per_site: Project
    ) -> None:
        run = _launch(per_site, _ENDED_BY_QUIT)
        run.wait_for("ready_0.txt", "ready_1.txt")
        run.stop(signal.SIGQUIT)  # `kill -QUIT`: no terminal, one process
        assert run.finish(timeout=30) == 2, run.text
        _assert_aborted(run)

    def test_a_site_that_ignores_stop_still_ends_on_quit(self, per_site: Project) -> None:
        run = _launch(per_site, _IGNORES_STOP)
        run.wait_for("ready_0.txt", "ready_1.txt")
        run.stop(signal.SIGTERM)
        time.sleep(3)  # the sites ignore it: nothing else to wait for
        assert run.proc.poll() is None, run.text  # still waiting for the sites
        run.stop(signal.SIGQUIT, group=True)
        assert run.finish(timeout=30) == 2, run.text
        _assert_aborted(run)

    @pytest.mark.parametrize("block", ["sleep", "socket", "subprocess"])
    @pytest.mark.parametrize("first_stop", [False, True], ids=["alone", "after_ctrl_c"])
    def test_a_plain_run_ends_whatever_its_test_is_blocked_in(
        self, per_site: Project, block: str, first_stop: bool
    ) -> None:
        per_site.write("fixture.yaml", _SINGLE_FIXTURE)
        run = _launch(per_site, _SINGLE_RUN.format(block=_BLOCKS[block]), single=True)
        run.wait_for("ready.txt")
        if first_stop:
            run.stop(signal.SIGINT)
            run.wait_for("teardown.txt")
            assert run.proc.poll() is None, run.text
        run.stop(signal.SIGQUIT)  # no terminal, a signal to the one process
        assert run.finish(timeout=30) == 2, run.text
        assert "Ending the run now" in run.text, run.text  # said on the real stderr
        assert not (per_site.path / "cleaned.txt").exists(), run.text
        _assert_aborted(run)


_ORDER_CONFTEST = """
from pathlib import Path

from testerkit.execution.run_scope import RunScope

_finalize = RunScope.finalize


def _logged(self):
    if not self._finalized:
        Path("order.txt").open("a").write("RunEnded\\n")
    return _finalize(self)


RunScope.finalize = _logged
"""
_ORDER_BODY = """
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def late():
    yield
    Path("order.txt").open("a").write("session fixture torn down\\n")


def test_a(late):
    {act}
"""


class TestRunEndsAfterTeardown:
    @pytest.mark.parametrize(
        "act", ["pass", "raise KeyboardInterrupt"], ids=["ends", "interrupted"]
    )
    def test_the_run_ends_after_every_fixture_teardown(self, project: Project, act: str) -> None:
        project.write("fixture.yaml", _FIXTURE.split("sites:")[0])  # one site
        project.write("conftest.py", _ORDER_CONFTEST)
        run = _launch(project, _ORDER_BODY.format(act=act), single=True)
        run.finish()
        lines = (project.path / "order.txt").read_text().splitlines()
        assert lines == ["session fixture torn down", "RunEnded"], run.text


_SLOW_SHARED_DISCONNECT = """

def _disconnect(self):
    import time

    open("disconnecting.txt", "w").write("x")
    time.sleep(3)
    open("disconnected.txt", "w").write("x")


Instrument.disconnect = _disconnect
"""
_USES_SHARED = """
import os, time
from pathlib import Path

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


def test_x(dmm):
    Path(f"ready_{SIDE}.txt").write_text("x")
    time.sleep(120)
"""


class TestOrchestratorStopCounts:
    def test_a_press_while_shared_instruments_disconnect_does_not_interrupt_it(
        self, project: Project
    ) -> None:
        project.write("fakedrv.py", _DRIVERS + _SLOW_SHARED_DISCONNECT)
        run = _launch(project, _USES_SHARED)
        deadline = time.monotonic() + 90
        while not any((project.path / f"ready_{i}.txt").exists() for i in (0, 1)):
            assert time.monotonic() < deadline, run.text  # one site holds the instrument
            time.sleep(0.05)
        run.stop(signal.SIGTERM)  # the sites end; the orchestrator then disconnects
        run.wait_for("disconnecting.txt")
        run.stop(signal.SIGINT)  # the user keeps pressing
        assert run.finish(timeout=30) == 2, run.text
        assert (project.path / "disconnected.txt").exists(), run.text


class TestStopsThatMustNotBeLost:
    def test_a_process_holding_the_output_does_not_keep_a_finished_run_waiting(
        self, project: Project
    ) -> None:
        run = _launch(project, _LEAVES_PIPE_HOLDER, "-s")
        run.wait_for("ready_0.txt", "ready_1.txt")
        holders = [int((project.path / f"holder_{i}.pid").read_text()) for i in (0, 1)]
        try:
            run.stop(signal.SIGTERM)
            code = run.finish(timeout=40)
            assert code == 2, run.text
        finally:
            for pid in holders:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def test_the_output_a_site_wrote_before_it_ended_is_still_shown(self) -> None:
        runner = SiteRunner([ResolvedSite(site_index=0)], {0: UUT(uut_serial_number="A")})
        # a child of the site keeps the pipe open after the site is gone
        script = (
            "import subprocess, sys;"
            "holder = subprocess.Popen(['sleep','30'], start_new_session=True);"
            "print(holder.pid, flush=True);"
            "print('last words', flush=True)"
        )
        started = time.monotonic()
        results = runner.run([sys.executable, "-c", script])
        holder = int(results[0].output_lines[0])
        try:
            assert time.monotonic() - started < 20
            assert results[0].output_lines[1:] == ["last words"]
        finally:
            os.kill(holder, signal.SIGKILL)

    def test_one_ctrl_c_stops_a_tool_the_test_runs_and_starts_no_further_test(
        self, project: Project
    ) -> None:
        run = _launch(project, _TOOL_THEN_NEXT)
        run.wait_for("ready_0.txt", "ready_1.txt")
        # The terminal's Ctrl-C reaches the sites and their tool; the orchestrator never sees
        # it, so no stop is forwarded later: the site itself must stop the run.
        for side in (0, 1):
            for pid in (project.path / f"tool_{side}.pid").read_text().split():
                os.kill(int(pid), signal.SIGINT)
        run.finish()
        assert not (project.path / "next_started_0.txt").exists(), run.text
        assert not (project.path / "next_started_1.txt").exists(), run.text
        assert set(run.outcomes().values()) == {"terminated"}, run.text

    def test_a_stop_while_the_sites_start_starts_no_more(self, monkeypatch) -> None:
        started: list[object] = []
        real_popen = subprocess.Popen
        sites = [ResolvedSite(site_index=i) for i in range(3)]
        runner = SiteRunner(sites, {i: UUT(uut_serial_number=f"S{i}") for i in range(3)})

        def popen(*args, **kwargs):
            proc = real_popen(*args, **kwargs)
            started.append(proc)
            if len(started) == 1:
                os.kill(os.getpid(), signal.SIGTERM)  # the stop comes as the first one starts
            return proc

        monkeypatch.setattr(site_runner.subprocess, "Popen", popen)
        with pytest.raises(KeyboardInterrupt):
            # a site ends when the stop comes down its pipe
            runner.run([sys.executable, "-c", "import sys; sys.stdin.readline()"])
        assert len(started) == 1


# -- bodies for the single-run stop scenarios ---------------------------------------------------

_TEARDOWN_THEN_NEXT = """
import time
from pathlib import Path

import pytest


@pytest.fixture
def cleanup():
    yield
    Path("teardown_begun.txt").write_text("x")
    time.sleep(3)
    Path("teardown_done.txt").write_text("x")


def test_a(cleanup):
    pass


def test_next():
    Path("next_started.txt").write_text("x")
"""

# The test catches the first stop and goes on.
_SWALLOWS_STOP = """
import time
from pathlib import Path


def test_a():
    try:
        Path("ready.txt").write_text("x")  # in the `try`: a stop can come right after it
        time.sleep(120)
    except KeyboardInterrupt:
        Path("swallowed.txt").write_text("x")
    Path("second_wait.txt").write_text("x")
    time.sleep(4)
    Path("second_done.txt").write_text("x")


def test_next():
    Path("next_started.txt").write_text("x")
"""
_SWALLOWED_ENDING = (
    '    Path("second_wait.txt").write_text("x")\n'
    "    time.sleep(4)\n"
    '    Path("second_done.txt").write_text("x")\n'
)

# Holds the status-line thread, should it ever resume pytest's capture, until the run has closed
# that capture: the order in which the closed capture file was left as `sys.stdout`.
_HOLDS_A_CAPTURE_RESUME = """
import sys, threading

from _pytest.capture import SysCaptureBase

_held, _closed, _resumed = threading.Event(), threading.Event(), threading.Event()
_resume, _done = SysCaptureBase.resume, SysCaptureBase.done


def resume(self):
    if self.name != "stdout" or threading.current_thread().name != "testerkit-stop-output":
        return _resume(self)
    _held.set()
    _closed.wait(20)  # past its state check
    sys.stdout = self.tmpfile
    _resumed.set()


def done(self):
    _done(self)
    if self.name == "stdout" and _held.is_set():
        _closed.set()
        _resumed.wait(5)


SysCaptureBase.resume, SysCaptureBase.done = resume, done
"""

# Cleanup that forks a helper and ends it, as `multiprocessing` does on Linux.
_FORKS_A_HELPER = """
import multiprocessing, time
from pathlib import Path

import pytest


def _helper():
    time.sleep(120)


@pytest.fixture
def helper():
    yield
    process = multiprocessing.get_context("fork").Process(target=_helper)
    process.start()
    Path("helper_started.txt").write_text("x")
    process.terminate()
    process.join()
    Path("helper_joined.txt").write_text("x")


def test_a(helper):
    Path("ready.txt").write_text("x")
    time.sleep(120)
"""

_PLAIN_RUN = """
from pathlib import Path


def test_a():
    Path("ran.txt").write_text("x")
"""

# The run lingers after closing its log, so a Ctrl-\\ can arrive while the run closes.
_SLOW_LOG_CLOSE = """
import time
from pathlib import Path

from testerkit.data.event_log import EventLog

_close = EventLog.close


def _slow_close(self):
    _close(self)
    Path("log_path.txt").write_text(str(self.path))
    Path("closing.txt").write_text("x")  # the log is closed; the run is not over yet
    time.sleep(3)


EventLog.close = _slow_close
"""


def _single(project: Project, body: str, *extra: str) -> Launched:
    project.write("fixture.yaml", _FIXTURE.split("sites:")[0])  # one site
    return _launch(project, body, *extra, single=True)


class TestStopDuringTeardown:
    def test_a_stop_during_a_normal_teardown_lets_it_finish_then_stops_the_run(
        self, project: Project
    ) -> None:
        run = _single(project, _TEARDOWN_THEN_NEXT)
        run.wait_for("teardown_begun.txt")  # the teardown is under way, not just awaited
        run.stop(signal.SIGINT)
        assert run.finish() == 2, run.text
        assert (project.path / "teardown_done.txt").exists(), run.text
        assert not (project.path / "next_started.txt").exists(), run.text
        assert set(run.outcomes().values()) == {"terminated"}, run.text
        assert "teardown of" in run.text, run.text  # what the status line said was running
        query = RunsQuery()
        try:
            [row] = query.list_for_session(run.session_id)
        finally:
            query.close()
        assert row.message == "stopped with Ctrl-C", run.text


class TestAStopTheTestSwallows:
    # The owner's rule (2026-12-19): a running test is interrupted once, by its timeout or by
    # Ctrl-C; its own `finally:` finishes, then the run stops.
    def test_a_later_press_does_not_interrupt_the_test_again_and_the_run_stops_after_it(
        self, project: Project
    ) -> None:
        run = _single(project, _SWALLOWS_STOP)
        run.wait_for("ready.txt")
        run.stop(signal.SIGINT)
        run.wait_for("swallowed.txt", "second_wait.txt")
        run.stop(signal.SIGINT)  # a test body is running: this one only reports
        assert run.finish(timeout=30) == 2, run.text
        assert (project.path / "second_done.txt").exists(), run.text
        assert not (project.path / "next_started.txt").exists(), run.text
        assert set(run.outcomes().values()) == {"terminated"}, run.text

    def test_the_first_press_says_what_is_running_and_how_to_end_the_run(
        self, project: Project
    ) -> None:
        run = _single(project, _SWALLOWS_STOP)
        run.wait_for("ready.txt")
        run.stop(signal.SIGINT)
        assert run.finish(timeout=30) == 2, run.text
        assert "Stopping: the test test_body.py::test_a is interrupted" in run.text, run.text
        assert "Ctrl-\\ ends the run now" in run.text, run.text
        # it swallowed the only stop, and still no next test starts
        assert (project.path / "swallowed.txt").exists(), run.text
        assert not (project.path / "next_started.txt").exists(), run.text

    def test_a_swallowed_stop_in_the_last_test_still_ends_the_run_terminated(
        self, project: Project
    ) -> None:
        # The status line is still being written as the run ends (the conftest holds it there),
        # while the test goes on for a second.
        project.write("conftest.py", _HOLDS_A_CAPTURE_RESUME)
        ending = "    time.sleep(1)\n"
        body = _SWALLOWS_STOP.replace(_SWALLOWED_ENDING, ending).split("def test_next")[0]
        run = _single(project, body)
        run.wait_for("ready.txt")
        run.stop(signal.SIGINT)
        assert run.finish(timeout=30) == 2, run.text
        assert "Stopping: the test" in run.text, run.text
        assert set(run.outcomes().values()) == {"terminated"}, run.text


class TestForkedChildren:
    def test_a_helper_forked_in_cleanup_after_a_stop_can_be_terminated(
        self, project: Project
    ) -> None:
        run = _single(project, _FORKS_A_HELPER)
        run.wait_for("ready.txt")
        run.stop(signal.SIGTERM)
        assert run.finish(timeout=30) == 2, run.text
        assert (project.path / "helper_joined.txt").exists(), run.text
        # SIGTERM to a run of one process: recorded as stopped, ended, and it says why
        assert set(run.outcomes().values()) == {"terminated"}, run.text
        query = RunsQuery()
        try:
            [row] = query.list_for_session(run.session_id)
        finally:
            query.close()
        assert row.ended_at is not None
        assert row.message == "stopped by the system (SIGTERM)", run.text


def test_the_site_runner_imports_on_its_own() -> None:
    """Library code can import it before the pytest plugin (no import cycle)."""
    done = subprocess.run(
        [sys.executable, "-c", "import testerkit.execution.site_runner"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr


class TestWithoutSigquit:
    """Windows has no SIGQUIT: pytest must still start (the attribute is removed here)."""

    @staticmethod
    def _run_without(project: Project, *args: str) -> subprocess.CompletedProcess[str]:
        code = (
            "import signal, sys; del signal.SIGQUIT; import pytest; "
            "sys.exit(pytest.main(sys.argv[1:]))"
        )
        python_path = os.pathsep.join([str(project.path), os.environ.get("PYTHONPATH", "")])
        return subprocess.run(
            [sys.executable, "-c", code, str(project.path / "test_body.py"),
             f"--fixture-definition={project.path / 'fixture.yaml'}",
             f"--station-definition={project.path / 'station.yaml'}",
             f"--data-dir={resolve_data_dir()}", "-p", "no:cacheprovider", *args],
            cwd=project.path, capture_output=True, text=True, timeout=120,
            env={**os.environ, "PYTHONPATH": python_path},
        )  # fmt: skip

    def test_a_plain_run_passes(self, project: Project) -> None:
        project.write("fixture.yaml", _FIXTURE.split("sites:")[0])
        project.write("test_body.py", _PLAIN_RUN)
        done = self._run_without(project, f"--uut-serial-number=SN-{project.tag}-0")
        assert done.returncode == 0, done.stdout + done.stderr

    def test_a_multi_site_run_passes(self, project: Project) -> None:
        project.write("test_body.py", _PLAIN_RUN)
        done = self._run_without(
            project, f"--uut-serial-numbers=SN-{project.tag}-0,SN-{project.tag}-1"
        )
        assert done.returncode == 0, done.stdout + done.stderr


class TestQuitWhileTheRunCloses:
    def test_the_event_log_keeps_its_events(self, project: Project) -> None:
        project.write("conftest.py", _SLOW_LOG_CLOSE)
        run = _single(project, _PLAIN_RUN)
        run.wait_for("closing.txt")  # the main thread is closing the log
        run.stop(signal.SIGQUIT)
        run.finish(timeout=30)
        log = read_ipc_batches(Path((project.path / "log_path.txt").read_text()))
        assert log is not None, run.text  # the closed log was not opened again and emptied
        kinds = set(log.column("event_type").to_pylist())
        assert {"run.started", "run.ended"} <= kinds, (kinds, run.text)


class TestQuitInheritedAsIgnored:
    def test_kill_quit_still_ends_a_run_started_in_the_background(self, per_site: Project) -> None:
        per_site.write("fixture.yaml", _SINGLE_FIXTURE)
        run = _launch(
            per_site, _SINGLE_RUN.format(block=_BLOCKS["sleep"]), single=True, quit_ignored=True
        )
        run.wait_for("ready.txt")
        run.stop(signal.SIGQUIT)
        assert run.finish(timeout=30) == 2, run.text
        _assert_aborted(run)


@pytest.fixture
def make_stops():
    """Build StopSignals on a stand-in session (nothing of pytest is started); all released."""
    from testerkit.pytest_plugin.stop_signals import StopSignals  # absent before this change

    made: list[Any] = []

    def make(*, started: bool = True, **kwargs: Any) -> Any:
        plugins = SimpleNamespace(
            register=lambda *a, **k: None,
            unregister=lambda *a, **k: None,
            get_plugin=lambda *a: None,
        )
        session = SimpleNamespace(config=SimpleNamespace(pluginmanager=plugins))
        defaults: dict[str, Any] = {
            "end_run": lambda: None,
            "targets": dict,
            "grace": 30.0,
            "worker": False,
        }
        stops = StopSignals(session, **{**defaults, **kwargs})  # type: ignore[arg-type]
        stops._write = lambda text: None  # type: ignore[method-assign]  # print nothing
        if started:
            stops._start_actor()  # the acting thread, without taking any signal handler
        made.append(stops)
        return stops

    yield make
    for stops in made:
        stops.release()


@contextlib.contextmanager
def _fresh_signals():
    """The process's own signal handlers and wake-up descriptor are put aside (this very run
    holds them) and given back afterwards."""
    wanted = (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT)
    saved = {s: signal.getsignal(s) for s in wanted}
    fd = signal.set_wakeup_fd(-1)
    for s in wanted:
        signal.signal(s, signal.SIG_DFL)
    try:
        yield
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)
        signal.set_wakeup_fd(fd)


def _drive(generator: Any) -> None:
    """Run a hook wrapper to its yield and let it finish."""
    next(generator)
    try:
        generator.send(None)
    except StopIteration:
        pass


_PHASES = [
    ("start", "raise"),
    ("between", "raise"),
    ("setup", "raise"),
    ("call", "raise"),
    ("teardown", "defer"),
    ("finish", "report"),
    ("closing", "report"),
    ("cleanup", "report"),
]


class TestTheDecisionTable:
    """One row per phase: what the first press does, and what every later press does."""

    @pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
    @pytest.mark.parametrize(("phase", "first"), _PHASES)
    def test_the_first_press_in_each_phase(self, make_stops, phase: str, first: str, sig) -> None:
        stops = make_stops()
        stops.enter(phase, "x")
        if first == "raise":
            with pytest.raises(KeyboardInterrupt):
                stops.stop(sig, None)
        else:
            stops.stop(sig, None)  # nothing is raised in the main thread
        assert stops._stopped
        for _ in range(3):  # later presses only report
            stops.stop(signal.SIGINT, None)
            stops.stop(signal.SIGTERM, None)

    @pytest.mark.parametrize(("phase", "first"), _PHASES)
    def test_without_an_acting_thread_every_press_raises_as_in_plain_pytest(
        self, make_stops, phase: str, first: str
    ) -> None:
        stops = make_stops(started=False)
        stops.enter(phase, "x")
        for _ in range(2):
            with pytest.raises(KeyboardInterrupt):
                stops.stop(signal.SIGINT, None)

    def test_a_press_in_a_teardown_ends_the_run_once_that_teardown_has_finished(
        self, make_stops
    ) -> None:
        stops = make_stops()
        item = SimpleNamespace(nodeid="t")
        generator = stops.pytest_runtest_teardown(item, None)
        next(generator)  # the teardown begins
        stops.stop(signal.SIGINT, None)  # does not raise
        with pytest.raises(KeyboardInterrupt):
            generator.send(None)  # it finished; now the run stops

    def test_a_press_during_cleanup_inside_a_call_waits_for_it(self, make_stops) -> None:
        stops = make_stops()
        stops.enter("call", "x")
        with stops.cleaning_up():
            stops.stop(signal.SIGINT, None)  # does not raise
            stops.stop(signal.SIGTERM, None)
        assert stops._stopped

    def test_a_test_that_swallowed_the_stop_lets_no_next_test_start(self, make_stops) -> None:
        stops = make_stops()
        stops.enter("call", "x")
        with pytest.raises(KeyboardInterrupt):
            stops.stop(signal.SIGINT, None)  # the test body swallows this one
        with pytest.raises(KeyboardInterrupt):
            next(stops.pytest_runtest_protocol(SimpleNamespace(nodeid="t"), None))

    def test_a_press_once_pytest_took_the_stop_never_raises(self, make_stops) -> None:
        stops = make_stops()
        stops.acted()
        for phase, _ in _PHASES:
            stops.enter(phase, "x")
            stops.stop(signal.SIGINT, None)
            stops.stop(signal.SIGTERM, None)

    @pytest.mark.parametrize(
        ("phase", "action", "says"),
        [
            ("call", "report", "is still running; the run stops once it has ended"),
            ("between", "report", "the run is stopping"),
            ("teardown", "defer", "the run stops once this teardown"),
            ("closing", "report", "Cleanup is still running"),
        ],
    )
    def test_the_status_line_says_what_is_really_running(
        self, phase: str, action: str, says: str
    ) -> None:
        from testerkit.pytest_plugin.stop_signals import StopSignals

        assert says in StopSignals._status(phase, action, "the thing")
        assert "Ctrl-\\" in StopSignals._status(phase, action, "the thing")

    def test_only_the_orchestrator_prints_the_status_of_a_run_with_sites(self, make_stops) -> None:
        printed: dict[str, list[str]] = {"site": [], "orchestrator": []}
        for name, worker in (("site", True), ("orchestrator", False)):
            stops = make_stops(worker=worker)
            stops._write = printed[name].append  # type: ignore[method-assign]
            stops.enter("teardown", "teardown of t")
            stops.stop(signal.SIGTERM, None)
            stops.stop(signal.SIGINT, None)  # another signal of a press is simply another press
        deadline = time.monotonic() + 5
        while not printed["orchestrator"] and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.2)
        assert printed["orchestrator"], printed
        assert printed["site"] == [], printed  # the site printed nothing


class TestAnInterruptedTestIsInterruptedOnce:
    def test_a_test_its_timeout_interrupted_is_not_interrupted_again_by_ctrl_c(
        self, make_stops
    ) -> None:
        stops = make_stops()
        next(stops.pytest_runtest_protocol(SimpleNamespace(nodeid="t"), None))
        stops.enter("call", "x")
        stops.note_interrupted()  # the step's timeout interrupted it
        stops.stop(signal.SIGINT, None)  # does not raise in the test
        generator = stops.pytest_runtest_call(SimpleNamespace(nodeid="t"))
        next(generator)
        with pytest.raises(KeyboardInterrupt):
            generator.send(None)  # the run stops once that test has ended

    def test_the_next_test_can_be_interrupted_again(self, make_stops) -> None:
        stops = make_stops()
        stops.note_interrupted()
        next(stops.pytest_runtest_protocol(SimpleNamespace(nodeid="t"), None))  # a new test starts
        stops.enter("call", "x")
        with pytest.raises(KeyboardInterrupt):
            stops.stop(signal.SIGINT, None)

    def test_what_runs_now_is_readable_from_one_place(self, make_stops) -> None:
        stops = make_stops()
        stops.enter("call", "the test test_x.py::test_a")
        assert stops.running == "the test test_x.py::test_a"

    def test_a_site_tells_its_orchestrator_what_it_runs(
        self, make_stops, tmp_path, monkeypatch
    ) -> None:
        from testerkit.pytest_plugin.stop_signals import STATUS_FILE_ENV

        monkeypatch.setenv(STATUS_FILE_ENV, str(tmp_path / "site_0.txt"))
        stops = make_stops(worker=True)
        stops.enter("call", "the test test_x.py::test_a")
        assert (tmp_path / "site_0.txt").read_text() == "the test test_x.py::test_a"

    def test_the_first_press_is_reported_with_the_name_of_what_is_interrupted(
        self, make_stops
    ) -> None:
        printed: list[str] = []
        stops = make_stops()
        stops._write = printed.append  # type: ignore[method-assign]
        stops.enter("call", "the test test_x.py::test_a")
        with pytest.raises(KeyboardInterrupt):
            stops.stop(signal.SIGINT, None)
        deadline = time.monotonic() + 5
        while not printed and time.monotonic() < deadline:
            time.sleep(0.02)
        assert "the test test_x.py::test_a" in printed[0], printed


class TestASequenceDecidesThroughTheGate:
    """While a sequence with cleanup steps runs it, not the phase, decides what a press does."""

    class _Gate:
        def __init__(self, interruptible: bool) -> None:
            self.active = True
            self.interruptible = interruptible
            self.arrived = 0
            self.step: str | None = None

        def take_interrupt(self) -> bool:
            return self.interruptible

        def stop_arrived(self) -> None:
            self.arrived += 1

        def running_cleanup_step(self) -> str | None:
            return self.step

    def test_a_press_the_gate_allows_raises_whatever_the_phase_says(self, make_stops) -> None:
        stops = make_stops()
        stops.gate = self._Gate(interruptible=True)
        stops.enter("finish", "x")  # the phase lags: it says nothing can be interrupted
        with pytest.raises(KeyboardInterrupt):
            stops.stop(signal.SIGINT, None)
        assert stops.gate.arrived == 1

    def test_a_press_the_gate_holds_never_raises_whatever_the_phase_says(self, make_stops) -> None:
        stops = make_stops()
        stops.gate = self._Gate(interruptible=False)
        stops.enter("setup", "x")  # the phase lags: the test body is already running
        stops.stop(signal.SIGINT, None)
        stops.stop(signal.SIGTERM, None)
        assert stops.gate.arrived == 2

    def test_the_loop_is_left_to_the_sequence_until_it_is_done(self, make_stops) -> None:
        stops = make_stops()
        stops.gate = self._Gate(interruptible=False)
        stops.stop(signal.SIGINT, None)
        list(_drive_protocol(stops))  # no next test is refused: the sequence's cleanup steps run
        stops.gate.active = False
        with pytest.raises(KeyboardInterrupt):
            list(_drive_protocol(stops))

    def test_the_status_line_names_the_cleanup_step_running(self, make_stops) -> None:
        printed: list[str] = []
        stops = make_stops()
        stops._write = printed.append  # type: ignore[method-assign]
        stops.gate = self._Gate(interruptible=False)
        stops.gate.step = "power_off"
        stops.stop(signal.SIGINT, None)
        deadline = time.monotonic() + 5
        while not printed and time.monotonic() < deadline:
            time.sleep(0.02)
        assert "'power_off'" in printed[0], printed


def _drive_protocol(stops: Any) -> Any:
    generator = stops.pytest_runtest_protocol(SimpleNamespace(nodeid="t"), None)
    next(generator)
    yield


class TestNoSigquitNoHint:
    def test_the_status_never_mentions_ctrl_backslash_where_sigquit_does_not_exist(
        self, monkeypatch
    ) -> None:
        from testerkit.pytest_plugin import stop_signals

        monkeypatch.setattr(stop_signals, "SIGQUIT", None)
        for phase, action in (("call", "report"), ("teardown", "defer"), ("closing", "report")):
            assert "Ctrl-" not in stop_signals.StopSignals._status(phase, action, "x")


class TestHandlersOnlyReport:
    def test_the_quit_handler_returns_at_once_and_the_acting_thread_does_the_work(
        self, make_stops, monkeypatch
    ) -> None:
        exits: list[int] = []
        monkeypatch.setattr(os, "_exit", exits.append)
        lock = threading.Lock()  # what the main thread holds while it writes an event
        done: list[str] = []

        def disconnect() -> None:
            with lock:  # the driver's first act is to emit an event
                done.append("a")

        stops = make_stops(
            targets=lambda: {"a": disconnect}, end_run=lambda: done.append("r"), grace=20.0
        )
        started = time.monotonic()
        with lock:
            stops.skip_cleanup(signal.SIGQUIT, None)  # the handler, as the signal runs it
            returned = time.monotonic() - started
            time.sleep(0.3)  # the main thread still holds the lock
        deadline = time.monotonic() + 10
        while not exits and time.monotonic() < deadline:
            time.sleep(0.02)
        assert returned < 0.2, "the handler did work itself"
        assert done == ["a", "r"], done  # disconnected once the lock was free, then recorded
        assert exits == [2]

    def test_a_dead_acting_thread_is_started_again_by_the_quit_handler(
        self, make_stops, monkeypatch
    ) -> None:
        exits: list[int] = []
        monkeypatch.setattr(os, "_exit", exits.append)
        stops = make_stops(started=False)
        stops.skip_cleanup(signal.SIGQUIT, None)
        deadline = time.monotonic() + 10
        while not exits and time.monotonic() < deadline:
            time.sleep(0.02)
        assert exits == [2]


class TestSessionsDoNotDisturbEachOther:
    def test_handlers_and_descriptor_are_given_back_and_a_late_quit_ends_quietly(
        self, make_stops
    ) -> None:
        with _fresh_signals():
            stops = make_stops(started=False)
            stops.install()
            assert signal.getsignal(signal.SIGQUIT) == stops.skip_cleanup
            ours = signal.set_wakeup_fd(-1)
            assert ours != -1  # the descriptor was taken
            signal.set_wakeup_fd(ours)
            stops.release()
            assert signal.getsignal(signal.SIGINT) == signal.SIG_DFL
            assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
            # the run is recorded by now: Ctrl-\\ must not dump core
            assert signal.getsignal(signal.SIGQUIT) not in (signal.SIG_DFL, signal.SIG_IGN)
            assert signal.set_wakeup_fd(-1) == -1  # nobody holds the descriptor any more

    def test_a_second_session_in_one_process_is_protected_too(self, make_stops) -> None:
        with _fresh_signals():
            first = make_stops(started=False)
            first.install()
            first.release()  # Ctrl-\\ now ends the process quietly
            second = make_stops(started=False)
            second.install()
            assert signal.getsignal(signal.SIGQUIT) == second.skip_cleanup
            assert signal.getsignal(signal.SIGINT) == second.stop
            second.release()

    def test_a_released_sessions_handler_is_replaced_never_called_or_restored(
        self, make_stops
    ) -> None:
        with _fresh_signals():
            old = make_stops(started=False)
            old.release()
            signal.signal(signal.SIGINT, old.stop)  # left behind by the finished session
            new = make_stops(started=False)
            new.install()
            assert signal.getsignal(signal.SIGINT) == new.stop
            new.release()
            assert signal.getsignal(signal.SIGINT) == signal.SIG_DFL  # not old.stop

    def test_a_finished_session_is_not_kept_alive(self) -> None:
        import gc
        import weakref

        from testerkit.pytest_plugin import stop_signals

        def finished_session() -> weakref.ref[Any]:
            # A function of its own: before Python 3.13 a frame can keep a copy of its locals.
            plugins = SimpleNamespace(register=lambda *a: None, unregister=lambda *a: None)
            session = SimpleNamespace(config=SimpleNamespace(pluginmanager=plugins))
            with _fresh_signals():
                stops = stop_signals.StopSignals(
                    session,  # type: ignore[arg-type]
                    end_run=lambda: None,
                    targets=dict,
                    grace=5.0,
                    worker=False,
                )
                stops.install()
                actor = stops._actor
                stops.release()
                assert actor is not None
                actor.join(5)  # the acting thread ends with the session
            return weakref.ref(stops)

        ref = finished_session()
        gc.collect()
        assert ref() is None
        assert all(r() is not None for r in stop_signals._live)  # nothing dead is listed

    def test_a_forked_child_gets_the_default_signals_back_whatever_ran_before(
        self, make_stops
    ) -> None:
        with _fresh_signals():
            outer = make_stops(started=False)
            outer.install()
            inner = make_stops(started=False)  # an in-process pytester run inside the first
            inner.install()  # takes nothing: the outer's handlers are in place
            inner.release()
            read, write = os.pipe()
            pid = os.fork()
            if pid == 0:  # the child
                os.write(write, repr(signal.getsignal(signal.SIGTERM)).encode())
                os._exit(0)
            os.waitpid(pid, 0)
            seen = os.read(read, 100).decode()
            outer.release()
            assert "SIG_DFL" in seen, seen


class TestEndingTheRunNow:
    @pytest.fixture(autouse=True)
    def _no_real_exit(self, monkeypatch):
        self.exits: list[int] = []
        monkeypatch.setattr(os, "_exit", self.exits.append)

    def test_every_instrument_is_disconnected_though_one_driver_blocks(self, make_stops) -> None:
        gate = threading.Event()
        done: list[str] = []
        stops = make_stops(
            grace=1.0,
            targets=lambda: {
                "a": gate.wait,
                "b": lambda: done.append("b"),
                "c": lambda: done.append("c"),
            },
            end_run=lambda: done.append("recorded"),
        )
        stops._end_now()
        gate.set()
        assert sorted(done) == ["b", "c", "recorded"]
        assert done[-1] == "recorded"  # recorded after the disconnects
        assert self.exits[0] == 2

    def test_a_blocked_terminal_does_not_stop_the_instruments_or_the_exit(self, make_stops) -> None:
        gate = threading.Event()
        done: list[str] = []
        stops = make_stops(
            targets=lambda: {"a": lambda: done.append("a")}, end_run=lambda: done.append("r")
        )
        stops._write = lambda text: gate.wait()  # type: ignore[method-assign]  # paused terminal
        started = time.monotonic()
        stops._end_now()
        gate.set()
        assert done == ["a", "r"]
        assert self.exits and time.monotonic() - started < 5

    def test_the_session_is_left_to_the_thread_that_is_closing_it(self, make_stops) -> None:
        recorded: list[str] = []
        stops = make_stops(
            end_run=lambda: recorded.append("r"),
            targets=lambda: {"a": lambda: recorded.append("a")},
        )
        stops.ending.acquire()  # the main thread is closing the session
        stops._end_now()
        assert recorded == ["a"]  # the instrument went; the log was not touched
        assert self.exits == []

    def test_a_forked_child_does_nothing(self, make_stops) -> None:
        recorded: list[str] = []
        stops = make_stops(end_run=lambda: recorded.append("r"))
        stops._pid = -1
        stops._end_now()
        assert recorded == [] and self.exits == []


class TestTheOrchestratorForwardsBeforeItPrints:
    def test_a_blocked_status_does_not_hold_back_the_signal_to_the_sites(self, tmp_path) -> None:
        marker = tmp_path / "site_got_quit.txt"
        script = (
            "import os, signal, time;"
            "signal.signal(signal.SIGQUIT, "
            f"lambda *a: (open({str(marker)!r}, 'w').write('x'), os._exit(0)));"
            "print('up', flush=True); time.sleep(60)"
        )
        gate = threading.Event()

        def blocked(text: str) -> None:
            gate.wait()

        seen: list[float] = []
        spoke = threading.Event()  # the clock starts here, however long the site took to start

        def watch() -> None:
            if not spoke.wait(60):
                return
            started = time.monotonic()
            while not marker.exists() and time.monotonic() - started < 15:
                time.sleep(0.05)
            seen.append(time.monotonic() - started)
            gate.set()

        threading.Thread(target=watch, daemon=True).start()
        up = threading.Semaphore(0)  # the site says so once its own handler is set
        _signal_self_when(up, signal.SIGQUIT)

        def said(site_index: int, line: str) -> None:
            spoke.set()
            up.release()

        runner = SiteRunner(
            [ResolvedSite(site_index=0)], {0: UUT(uut_serial_number="A")}, child_grace_seconds=3
        )
        with pytest.raises(KeyboardInterrupt):
            runner.run(
                [sys.executable, "-c", script],
                on_output=said,
                on_status=blocked,
            )
        deadline = time.monotonic() + 5
        while not seen and time.monotonic() < deadline:
            time.sleep(0.05)  # the watcher polls; the run may end first
        assert seen and seen[0] < 10, "the site was not told while the status print was blocked"


_BUSY = """
from pathlib import Path

import pytest


@pytest.mark.parametrize("i", range(3000))
def test_a(i, dmm_left, measure):
    if i == 5:
        Path("ready.txt").write_text("x")
    measure("v", float(i))
"""


class TestManyQuitsAtRandomMoments:
    def test_every_quit_in_a_busy_run_disconnects_the_instrument(self, tmp_path: Path) -> None:
        """The handler runs on the main thread, often while it writes an event; it must only
        wake the thread that acts (before this, about one quit in twelve left the instrument
        connected until the timer ended the process)."""
        import random
        from concurrent.futures import ThreadPoolExecutor

        def one(i: int) -> str | None:
            found = Project(tmp_path / f"busy{i}", uuid4().hex[:8])
            found.path.mkdir()
            found.station({"dmm_left": found.resource("LLL")})
            found.write("fakedrv.py", _DRIVERS + _MARK_DISCONNECT)
            found.write("fixture.yaml", _SINGLE_FIXTURE)
            run = _launch(found, _BUSY, single=True)
            try:
                run.wait_for("ready.txt")
                time.sleep(random.uniform(0, 2))
                run.stop(signal.SIGQUIT)
                code = run.finish(timeout=40)
            except BaseException as exc:  # noqa: BLE001 - reported with the others
                return f"run {i}: {str(exc)[:60]} ... {str(exc)[-1500:]}"  # the error is at the end
            marker = found.path / f"disc_LLL-{found.tag}.txt"
            if code != 2 or not marker.exists():
                return f"run {i}: exit {code}, disconnected={marker.exists()}\n{run.text[-600:]}"
            return None

        with ThreadPoolExecutor(4) as pool:
            failures = [f for f in pool.map(one, range(24)) if f]
        assert not failures, "\n".join(failures)


_USES_SHARED_QUICKLY = """
import os
from pathlib import Path

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", "x")


def test_x(dmm):
    Path(f"ready_{SIDE}.txt").write_text("x")
"""


class TestOrchestratorCleanup:
    def test_one_ctrl_c_while_shared_instruments_disconnect_lets_it_finish(
        self, project: Project
    ) -> None:
        project.write("fakedrv.py", _DRIVERS + _SLOW_SHARED_DISCONNECT)
        run = _launch(project, _USES_SHARED_QUICKLY)  # the sites end by themselves
        run.wait_for("disconnecting.txt")
        run.stop(signal.SIGINT)  # the first press, during the orchestrator's own cleanup
        run.finish(timeout=30)
        assert (project.path / "disconnected.txt").exists(), run.text


class TestEveryStopIsForwarded:
    def test_a_second_and_third_stop_reach_the_sites_too(self, tmp_path) -> None:
        seen = tmp_path / "terms.txt"
        script = f"""import os, sys
seen = {str(seen)!r}
print('up', flush=True)
for n in range(3):  # each stop is a line down the site's pipe
    assert sys.stdin.readline() == 'stop stopped by the system (SIGTERM)\\n'
    open(seen, 'a').write('x')
    print('got', flush=True)
os._exit(0)
"""
        said = threading.Semaphore(0)  # up, then each stop it got: the next one waits for that
        _signal_self_when(said, signal.SIGTERM, times=3)
        runner = SiteRunner([ResolvedSite(site_index=0)], {0: UUT(uut_serial_number="A")})
        with pytest.raises(KeyboardInterrupt):
            runner.run(
                [sys.executable, "-c", script],
                on_output=lambda site_index, line: said.release(),
                on_status=lambda text: None,
            )
        assert seen.read_text() == "xxx"

    def test_a_stop_that_comes_while_one_is_forwarded_is_forwarded_too(self, monkeypatch) -> None:
        runner = SiteRunner([ResolvedSite(site_index=0)], {0: UUT(uut_serial_number="A")})
        done = threading.Event()
        site = threading.Thread(target=done.wait, args=(10,), daemon=True)
        forwarded: list[int] = []

        def forward(reason: str | None = None) -> None:
            forwarded.append(runner._stops)
            if len(forwarded) == 1:
                runner._stops += 1  # the second press
            else:
                done.set()

        monkeypatch.setattr(runner, "_propagate_termination", forward)
        runner._stops = 1
        site.start()
        runner._wait_for_sites([site], {}, lambda text: None)
        assert forwarded == [1, 2]


class TestPausedOutput:
    def test_ctrl_backslash_ends_the_wait_though_the_output_is_blocked(self, tmp_path) -> None:
        script = (
            "import time\n"
            "for i in range(100000):\n"
            "    print('line', i, flush=True)\n"
            "    time.sleep(0.01)\n"
        )
        gate = threading.Event()

        up = threading.Semaphore(0)
        spoke: list[float] = []  # the clocks start here, however long the site took to start

        def blocked(site_index: int, line: str) -> None:
            if not spoke:
                spoke.append(time.monotonic())
                threading.Timer(25, gate.set).start()  # lets the test end either way
            up.release()
            gate.wait()  # a paused terminal

        _signal_self_when(up, signal.SIGQUIT)
        runner = SiteRunner(
            [ResolvedSite(site_index=0)], {0: UUT(uut_serial_number="A")}, child_grace_seconds=3
        )
        try:
            with pytest.raises(KeyboardInterrupt):
                runner.run([sys.executable, "-c", script], on_output=blocked)
            took = time.monotonic() - spoke[0]
        finally:
            gate.set()
        assert took < 15, f"the wait went on for {took:.0f} s with the sites gone"


# The first session ends; the second must still end on Ctrl-\\ with its instrument disconnected.
_TWO_SESSIONS = """
import os, signal, time
from pathlib import Path


def test_a(dmm_left):
    first = Path("first_done.txt")
    if not first.exists():
        first.write_text("x")
        return
    for old in Path(".").glob("disc_*.txt"):
        old.unlink()  # the first session's own disconnect
    Path("second_ready.txt").write_text("x")
    os.kill(os.getpid(), signal.SIGQUIT)
    time.sleep(30)
"""

_INNER_THEN_STOP = """
import multiprocessing, time
from pathlib import Path

import pytest


def _helper():
    time.sleep(120)


@pytest.fixture
def helper():
    yield
    process = multiprocessing.get_context("fork").Process(target=_helper)
    process.start()
    process.terminate()
    process.join()
    Path("helper_joined.txt").write_text("x")


def test_outer(helper):
    import pytest as inner

    Path("inner_test.py").write_text("def test_i():\\n    pass\\n")
    inner.main(["inner_test.py", "-q", "-p", "no:cacheprovider", "--data-dir=__DATA__"])
    Path("inner_done.txt").write_text("x")
    time.sleep(120)
"""


class TestSeveralSessionsInOneProcess:
    def test_a_second_pytest_main_still_ends_on_ctrl_backslash(self, per_site: Project) -> None:
        per_site.write("fixture.yaml", _SINGLE_FIXTURE)
        code = "import sys, pytest; a = sys.argv[1:]; pytest.main(a); sys.exit(pytest.main(a))"
        run = _launch(per_site, _TWO_SESSIONS, single=True, launcher=("-c", code))
        assert run.finish(timeout=60) == 2, run.text
        assert (per_site.path / "second_ready.txt").exists(), run.text
        marker = per_site.path / f"disc_LLL-{per_site.tag}.txt"
        assert marker.exists(), run.text  # the second session disconnected before it ended

    def test_an_in_process_pytester_run_leaves_the_outer_session_protected(
        self, project: Project
    ) -> None:
        body = _INNER_THEN_STOP.replace("__DATA__", str(resolve_data_dir()))
        run = _single(project, body)
        run.wait_for("inner_done.txt")
        run.stop(signal.SIGINT)
        assert run.finish(timeout=30) == 2, run.text
        assert (project.path / "helper_joined.txt").exists(), run.text


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")
@pytest.mark.parametrize(
    "wrapper",
    [[], ["uv", "run", "--no-project", "--python", sys.executable]],  # the testerkit under test
    ids=["plain", "uv_run"],
)
def test_one_ctrl_typed_in_a_terminal_counts_once(project: Project, wrapper: list[str]) -> None:
    """The character a terminal turns into Ctrl-C, typed once, with and without `uv run`."""
    project.write("test_body.py", _SLOW_TEARDOWN.format(seconds=8))
    launch = wrapper or [sys.executable, "-m"]
    command = [
        *launch, "pytest", str(project.path / "test_body.py"), "-v",
        f"--fixture-definition={project.path / 'fixture.yaml'}",
        f"--station-definition={project.path / 'station.yaml'}",
        f"--uut-serial-numbers=SN-{project.tag}-0,SN-{project.tag}-1",
        f"--data-dir={resolve_data_dir()}",
        "-p", "no:cacheprovider", "-p", "no:randomly",
    ]  # fmt: skip
    pid, master = pty.fork()
    if pid == 0:  # the child, on the terminal's slave side
        os.chdir(project.path)
        os.execvpe(command[0], command, {**os.environ, "PYTHONPATH": str(project.path)})
    code = None
    # Not select(): it refuses a descriptor of 1024 or higher, which a worker that has run many
    # tests in one process reaches.
    watch = selectors.DefaultSelector()
    watch.register(master, selectors.EVENT_READ)
    try:
        deadline = time.monotonic() + 120
        while not all((project.path / f"ready_{i}.txt").exists() for i in (0, 1)):
            assert time.monotonic() < deadline, "the sites never got to their test"
            try:
                os.read(master, 65536) if watch.select(0.1) else None
            except OSError:
                break
        os.write(master, b"\x03")
        end = time.monotonic() + 60
        while code is None and time.monotonic() < end:
            if watch.select(0.2):
                try:
                    os.read(master, 65536)
                except OSError:
                    pass
            done, status = os.waitpid(pid, os.WNOHANG)
            code = os.waitstatus_to_exitcode(status) if done else None
    finally:
        if code is None:
            os.killpg(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
        watch.close()
        os.close(master)
    assert code == 2
    assert (project.path / "cleaned_0.txt").exists()
    assert (project.path / "cleaned_1.txt").exists()


# A test that fails once and is retried; the fixtures write a file when they come down. Files carry
# the process id, so every site of a run counts for itself.
_RETRIED = """
import os
import time
from pathlib import Path

import pytest

PID = os.getpid()


@pytest.fixture(scope="session")
def rig():
    Path(f"rig_up_{PID}.txt").write_text("x")
    yield
    Path(f"rig_off_{PID}.txt").write_text("x")


@pytest.fixture(scope="module")
def mod(rig):
    yield
    Path(f"mod_off_{PID}.txt").write_text("x")


@pytest.mark.flaky(reruns=3, reruns_delay={delay})
def test_a(mod):
    tries = len(list(Path(".").glob(f"try_{PID}_*.txt")))
    Path(f"try_{PID}_{tries + 1}.txt").write_text("x")
    if tries == 0:
        raise AssertionError("the first attempt fails")
    Path(f"second_body_{PID}.txt").write_text("x")
    time.sleep(20)
"""


def _count(run: Launched, pattern: str) -> int:
    return len(list(run.project.path.glob(pattern)))


def _wait_count(run: Launched, pattern: str, count: int) -> None:
    deadline = time.monotonic() + 60
    while _count(run, pattern) < count:
        assert run.proc.poll() is None, f"the run ended early:\n{run.text}"
        assert time.monotonic() < deadline, f"never saw {count} of {pattern}:\n{run.text}"
        time.sleep(0.05)


class TestStopWhileATestIsRetried:
    @pytest.mark.parametrize("sites", [1, 2])
    def test_a_stop_in_the_delay_before_a_retry_starts_no_attempt(
        self, project: Project, sites: int
    ) -> None:
        body = _RETRIED.replace("{delay}", "15")
        run = _single(project, body) if sites == 1 else _launch(project, body)
        _wait_count(run, "try_*_1.txt", sites)
        time.sleep(1)  # the failed attempt is over; the retry waits out its delay
        run.stop(signal.SIGINT, group=True)
        assert run.finish(timeout=30) == 2, run.text
        assert _count(run, "try_*_2.txt") == 0, run.text
        assert _count(run, "second_body_*.txt") == 0, run.text
        assert _count(run, "mod_off_*.txt") == sites, run.text
        assert _count(run, "rig_off_*.txt") == sites, run.text
        assert set(run.outcomes().values()) == {"terminated"}, run.text

    @pytest.mark.parametrize("sites", [1, 2])
    def test_a_stop_in_the_retry_tears_down_the_session_and_module_fixtures(
        self, project: Project, sites: int
    ) -> None:
        body = _RETRIED.replace("{delay}", "0")
        run = _single(project, body) if sites == 1 else _launch(project, body)
        _wait_count(run, "second_body_*.txt", sites)
        run.stop(signal.SIGINT, group=True)
        assert run.finish(timeout=30) == 2, run.text
        assert _count(run, "mod_off_*.txt") == sites, run.text
        assert _count(run, "rig_off_*.txt") == sites, run.text
        assert set(run.outcomes().values()) == {"terminated"}, run.text


# Three further stops after the run is recorded and closed; pytest unconfigures later.
_CLOSED_CONFTEST = """
import time
from pathlib import Path

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_unconfigure(config):
    Path("closed.txt").write_text("x")
    time.sleep(8)
"""

_ONE_PASSING_TEST = """
def test_a():
    pass
"""


class TestPressesAfterTheRunClosed:
    @pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
    def test_a_press_keeps_the_exit_code_and_shows_no_traceback(
        self, project: Project, sig: int
    ) -> None:
        project.write("conftest.py", _CLOSED_CONFTEST)
        run = _single(project, _ONE_PASSING_TEST)
        run.wait_for("closed.txt")
        for _ in range(3):
            run.stop(sig)
            time.sleep(0.1)
        assert run.finish(timeout=30) == 0, run.text
        assert "Traceback" not in run.text and "KeyboardInterrupt" not in run.text, run.text

    def test_ctrl_backslash_ends_the_process_with_the_runs_exit_code(
        self, project: Project
    ) -> None:
        project.write("conftest.py", _CLOSED_CONFTEST)
        run = _single(project, _ONE_PASSING_TEST)
        run.wait_for("closed.txt")
        started = time.monotonic()
        run.stop(signal.SIGQUIT)
        assert run.finish(timeout=30) == 0, run.text
        assert time.monotonic() - started < 5, run.text


_MANY_SHORT_TESTS = """
import time
from pathlib import Path

import pytest


@pytest.mark.parametrize("n", range(60))
def test_many(dmm_left, n):
    Path(f"started_{n}.txt").write_text("x")
    time.sleep(0.2)
"""

_SLOW_COUNTED_DISCONNECT = """

def _disconnect(self):
    import time

    with open("disconnects.txt", "a") as handle:
        handle.write(self.resource.split("::")[0] + "\\n")
    time.sleep(3)


Instrument.disconnect = _disconnect
"""


class TestNothingGoesOnAfterCtrlBackslash:
    def test_no_test_starts_and_each_instrument_disconnects_once(self, per_site: Project) -> None:
        per_site.write("fakedrv.py", _DRIVERS + _SLOW_COUNTED_DISCONNECT)
        per_site.write("fixture.yaml", _SINGLE_FIXTURE)
        run = _launch(per_site, _MANY_SHORT_TESTS, single=True)
        run.wait_for("started_2.txt")
        before = len(list(per_site.path.glob("started_*.txt")))
        run.stop(signal.SIGQUIT)
        assert run.finish(timeout=30) == 2, run.text
        after = len(list(per_site.path.glob("started_*.txt")))
        assert after <= before + 1, run.text  # the one that was just starting, at most
        disconnects = (per_site.path / "disconnects.txt").read_text().split()
        assert disconnects.count(f"LLL-{per_site.tag}") == 1, (disconnects, run.text)


class TestAStoppedMultiSiteRunWritesItsOwnSessionEnded:
    def test_it(self, project: Project) -> None:
        run = _slow(project)
        run.wait_for("ready_0.txt", "ready_1.txt")
        run.stop(signal.SIGINT, group=True)
        assert run.finish() == 2, run.text
        store = EventStore()
        kinds: list[str] = []
        deadline = time.monotonic() + 2  # the session reaper adds one much later
        while time.monotonic() < deadline and "session.ended" not in kinds:
            kinds = [e["event_type"] for e in store.events(session_id=UUID(run.session_id))]
            time.sleep(0.2)
        assert "session.ended" in kinds, (kinds, run.text)


_XDIST_SLOW = """
import os
import time
from pathlib import Path

import pytest

PID = os.getpid()
WORKER = os.environ["PYTEST_XDIST_WORKER"]


@pytest.fixture
def slow():
    import testerkit.pytest_plugin as plugin

    released = Path(f"released_{PID}.txt")
    release = plugin.release_run_pool
    plugin.release_run_pool = lambda session: (released.write_text("x"), release(session))
    yield
    # Where a teardown switches off: the run has not disconnected its instruments yet.
    Path(f"connected_{PID}.txt").write_text(str(not released.exists()))
    if WORKER == "gw0":
        time.sleep(14)  # xdist ends the worker after 10 s


def test_a(slow, request):
    Path(f"up_{PID}.txt").write_text("x")
    if WORKER == "gw0":
        time.sleep(60)
    # The other ends by itself after the controller's stop, before xdist interrupts it.
    from testerkit.pytest_plugin import xdist_workers

    while not xdist_workers.noted_stop(request.config):
        time.sleep(0.05)


def test_next():
    Path(f"next_{PID}.txt").write_text("x")
"""


class TestXdistWorkersEndedAfterTenSeconds:
    def test_every_workers_run_is_recorded_terminated(self, project: Project) -> None:
        project.write("fixture.yaml", _FIXTURE.split("sites:")[0])
        run = _launch(project, _XDIST_SLOW, "-n", "2", "--dist", "each", single=True)
        run.sites = 2
        deadline = time.monotonic() + 90
        while len(list(project.path.glob("up_*.txt"))) < 2 and time.monotonic() < deadline:
            assert run.proc.poll() is None, run.text
            time.sleep(0.1)
        run.stop(signal.SIGTERM)  # the controller alone: it interrupts its workers
        run.finish(timeout=60)
        connected = [path.read_text() for path in project.path.glob("connected_*.txt")]
        assert connected == ["True"] * 2, run.text
        assert not list(project.path.glob("next_*.txt")), "a test started after the stop"
        # A run the worker did not end is closed as an orphan after the runs daemon's own
        # timeout; a run still missing or unfinished after that is lost.
        query = RunsQuery()
        try:
            deadline = time.monotonic() + resolve_orphan_timeout()
            while True:
                runs = query.list_for_session(run.session_id, include_incomplete=True)
                done = len(runs) == 2 and all(r.outcome is not None for r in runs)
                if done or time.monotonic() > deadline:
                    break
                time.sleep(0.5)
        finally:
            query.close()
        assert len(runs) == 2, f"a worker's run was lost: {len(runs)} of 2 recorded\n{run.text}"
        assert [str(r.outcome) for r in runs] == ["terminated"] * 2, run.text
        assert [r.message for r in runs] == [lifeline.STOPPED_BY_SIGTERM] * 2, run.text
        # The workers attach to the launched session: the controller starts and ends it, once.
        store = EventStore()
        try:
            kinds = [e["event_type"] for e in store.events(session_id=UUID(run.session_id))]
        finally:
            store.close()
        assert kinds.count("session.started") == 1, kinds
        assert kinds.count("session.ended") == 1, kinds


def test_an_xdist_worker_of_a_launched_session_only_attaches(monkeypatch) -> None:
    """A launched run (inherited session id) under ``-n``: the controller starts and ends the
    session, each worker attaches to it. Plain ``pytest -n`` keeps a session per process."""
    worker, controller = SimpleNamespace(workerinput={"workerid": "gw0"}), SimpleNamespace()
    launched = "5d1b8c3e-0000-4000-8000-000000000000"
    for config, session_id, attaches in (
        (worker, launched, True),
        (controller, launched, False),
        (worker, "", False),
    ):
        monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
        # A worker is told by its config, never by the variable a child process inherits.
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        assert is_xdist_worker_of_launched_session(config) is attaches  # type: ignore[arg-type]


_XDIST_QUIT = """
import os
import signal
import time
from pathlib import Path

import pytest


def test_slow_to_disconnect(dmm_left):
    Path("up_a.txt").write_text(str(os.getpid()))
    time.sleep(60)


def test_deaf_to_the_quit():
    signal.signal(signal.SIGQUIT, signal.SIG_IGN)
    Path("up_b.txt").write_text(str(os.getpid()))
    time.sleep(60)


def test_never_starts():
    Path("after.txt").write_text("x")
"""


class TestCtrlBackslashOnALaunchedXdistRun:
    def test_the_controller_ends_the_session_after_its_workers(self, per_site: Project) -> None:
        """Only the controller is signalled: it asks each worker to end, kills the one that
        does not after the grace period, starts no other, and then ends the session."""
        per_site.write("fakedrv.py", _DRIVERS + _SLOW_COUNTED_DISCONNECT)
        per_site.write("fixture.yaml", _SINGLE_FIXTURE)
        run = _launch(per_site, _XDIST_QUIT, "-n", "2", single=True)
        run.sites = 2
        run.wait_for("up_a.txt", "up_b.txt")
        run.stop(signal.SIGQUIT)
        assert run.finish(timeout=30) == 2, run.text
        assert not (per_site.path / "after.txt").exists(), run.text
        deaf = int((per_site.path / "up_b.txt").read_text())
        deadline = time.monotonic() + 5
        while Path(f"/proc/{deaf}").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not Path(f"/proc/{deaf}").exists(), run.text
        store = EventStore()
        try:
            events = store.events(session_id=UUID(run.session_id))
        finally:
            store.close()
        ended = [e for e in events if e["event_type"] in ("run.ended", "session.ended")]
        # The fence refuses a RunEnded that arrives after the session's end.
        assert [e["event_type"] for e in ended] == ["run.ended", "session.ended"], run.text
        assert ended[0]["outcome"] == "aborted", ended


_XDIST_FINISHES = """
import time


def test_quick():
    assert True


def test_slow():
    time.sleep(1)
    assert True
"""


class TestALaunchedXdistRunThatFinishes:
    def test_every_workers_run_is_recorded_before_the_session_ends(self, project: Project) -> None:
        project.write("fixture.yaml", _FIXTURE.split("sites:")[0])
        run = _launch(project, _XDIST_FINISHES, "-n", "2", single=True)
        assert run.finish(timeout=60) == 0, run.text
        store = EventStore()
        try:
            events = store.events(session_id=UUID(run.session_id))
        finally:
            store.close()
        ended = [e for e in events if e["event_type"] in ("run.ended", "session.ended")]
        # The fence refuses a RunEnded that arrives after the session's end.
        assert [e["event_type"] for e in ended] == ["run.ended", "run.ended", "session.ended"], (
            run.text
        )
        assert [e["outcome"] for e in ended[:2]] == ["passed", "passed"], ended
