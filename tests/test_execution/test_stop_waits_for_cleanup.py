"""Stopping a multi-site run waits for every site's cleanup.

Real orchestrator and site processes. The first stop (Ctrl-C, SIGTERM) reaches every site at
once and the run waits without a limit, however often it is pressed again. Ctrl-\\ (SIGQUIT) is
the other action: it ends the run now, without the rest of its cleanup. Each scenario is a
project in a temp dir with a fake driver; runs go to the project data dir under unique
serials and a unique session id (never a temp data dir).
"""

from __future__ import annotations

import os
import pty
import select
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
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import UUT
from testerkit.execution import site_runner
from testerkit.execution.site_runner import SiteRunner
from testerkit.execution.sites import ResolvedSite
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
                if len(runs) >= self.sites or time.monotonic() > deadline:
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
) -> Launched:
    project.write("test_body.py", body)
    session_id = str(uuid4())
    out = open(project.path / "out.txt", "w")  # noqa: SIM115
    python_path = os.pathsep.join([str(project.path), os.environ.get("PYTHONPATH", "")])
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "pytest", str(project.path / "test_body.py"), "-v",
            f"--fixture={project.path / 'fixture.yaml'}",
            f"--station={project.path / 'station.yaml'}",
            f"--uut-serial=SN-{project.tag}-0" if single
            else f"--uut-serials=SN-{project.tag}-0,SN-{project.tag}-1",
            f"--data-dir={resolve_data_dir()}",
            "-p", "no:cacheprovider", "-p", "no:randomly", *extra,
        ],
        stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=project.path,
        env={**os.environ, "PYTHONPATH": python_path, "_TESTERKIT_SESSION_ID": session_id},
        start_new_session=True,  # its own process group, so a group signal reaches only this run
        # a background job of a script inherits SIGQUIT as ignored
        preexec_fn=_ignore_quit if quit_ignored else None,
    )  # fmt: skip
    out.close()  # the run has its own handle
    return Launched(proc, project, session_id, time.monotonic(), 1 if single else 2)


def _slow(project: Project, seconds: int = 8) -> Launched:
    return _launch(project, _SLOW_TEARDOWN.format(seconds=seconds))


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
    @pytest.mark.parametrize("how", ["sigterm", "ctrl_c_to_the_group"])
    def test_a_teardown_longer_than_the_old_grace_finishes_on_every_site(
        self, project: Project, how: str
    ) -> None:
        run = _slow(project)
        run.wait_for("ready_0.txt", "ready_1.txt")
        if how == "sigterm":
            run.stop(signal.SIGTERM)
        else:  # one Ctrl-C: the orchestrator and both sites get it, once each
            run.stop(signal.SIGINT, group=True)
        code = run.finish()
        assert (project.path / "cleaned_0.txt").exists(), run.text
        assert (project.path / "cleaned_1.txt").exists(), run.text
        assert code == 2, run.text
        _assert_terminated(run)

    def test_it_says_what_each_site_is_doing_and_how_to_end_the_run(self, project: Project) -> None:
        run = _slow(project, seconds=6)
        run.wait_for("ready_0.txt", "ready_1.txt")
        run.stop(signal.SIGTERM)
        run.finish()
        text = run.text
        assert text.count("Waiting for cleanup") >= 1, text
        assert "Ctrl-\\" in text, text
        assert "test_waits_for_stop" in text.split("Waiting for cleanup", 1)[1], text

    @pytest.mark.xfail(
        reason="RemoteInstrumentProxy (instruments/server.py) leaves the reply to an "
        "interrupted call owed, so the next call reads it as its own; the fix is in that file",
        strict=True,
    )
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
        assert (project.path / "read_back_0.txt").exists(), run.text
        assert (project.path / "read_back_1.txt").exists(), run.text
        assert code == 2, run.text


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
        runner = SiteRunner([ResolvedSite(site_index=0)], {0: UUT(serial="A")})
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
        runner = SiteRunner(sites, {i: UUT(serial=f"S{i}") for i in range(3)})

        def popen(*args, **kwargs):
            proc = real_popen(*args, **kwargs)
            started.append(proc)
            if len(started) == 1:
                os.kill(os.getpid(), signal.SIGTERM)  # the stop comes as the first one starts
            return proc

        monkeypatch.setattr(site_runner.subprocess, "Popen", popen)
        with pytest.raises(KeyboardInterrupt):
            runner.run([sys.executable, "-c", "import time; time.sleep(30)"])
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

# The test catches the first stop and goes on, and a second wait needs a second one.
_SWALLOWS_STOP = """
import time
from pathlib import Path


def test_a():
    Path("ready.txt").write_text("x")
    try:
        time.sleep(120)
    except KeyboardInterrupt:
        Path("swallowed.txt").write_text("x")
    Path("second_wait.txt").write_text("x")
    time.sleep(120)


def test_next():
    Path("next_started.txt").write_text("x")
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


class TestAStopTheTestSwallows:
    def test_the_run_still_stops_and_a_later_press_raises_again(self, project: Project) -> None:
        run = _single(project, _SWALLOWS_STOP)
        run.wait_for("ready.txt")
        run.stop(signal.SIGINT)
        run.wait_for("swallowed.txt", "second_wait.txt")
        assert run.proc.poll() is None, run.text  # the test went on
        run.stop(signal.SIGINT)  # a test body is running: this one raises again
        assert run.finish(timeout=30) == 2, run.text
        assert not (project.path / "next_started.txt").exists(), run.text

    def test_a_test_that_swallows_the_only_stop_starts_no_next_test(self, project: Project) -> None:
        body = _SWALLOWS_STOP.replace(
            '    Path("second_wait.txt").write_text("x")\n    time.sleep(120)\n', ""
        )
        run = _single(project, body)
        run.wait_for("ready.txt")
        run.stop(signal.SIGINT)
        run.finish(timeout=30)
        assert not (project.path / "next_started.txt").exists(), run.text


class TestForkedChildren:
    def test_a_helper_forked_in_cleanup_after_a_stop_can_be_terminated(
        self, project: Project
    ) -> None:
        run = _single(project, _FORKS_A_HELPER)
        run.wait_for("ready.txt")
        run.stop(signal.SIGINT)
        assert run.finish(timeout=30) == 2, run.text
        assert (project.path / "helper_joined.txt").exists(), run.text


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
             f"--fixture={project.path / 'fixture.yaml'}",
             f"--station={project.path / 'station.yaml'}",
             f"--data-dir={resolve_data_dir()}", "-p", "no:cacheprovider", *args],
            cwd=project.path, capture_output=True, text=True, timeout=120,
            env={**os.environ, "PYTHONPATH": python_path},
        )  # fmt: skip

    def test_a_plain_run_passes(self, project: Project) -> None:
        project.write("fixture.yaml", _FIXTURE.split("sites:")[0])
        project.write("test_body.py", _PLAIN_RUN)
        done = self._run_without(project, f"--uut-serial=SN-{project.tag}-0")
        assert done.returncode == 0, done.stdout + done.stderr

    def test_a_multi_site_run_passes(self, project: Project) -> None:
        project.write("test_body.py", _PLAIN_RUN)
        done = self._run_without(project, f"--uut-serials=SN-{project.tag}-0,SN-{project.tag}-1")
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


def _stop_signals(**kwargs: Any) -> Any:
    """A StopSignals on a stand-in session (nothing of pytest is started)."""
    from testerkit.pytest_plugin.stop_signals import StopSignals  # absent before this change

    plugins = SimpleNamespace(
        register=lambda *a, **k: None, unregister=lambda *a, **k: None, get_plugin=lambda *a: None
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
    return stops


class TestStopSignalRules:
    """The rules of one press, without a process: what a stop does in each phase."""

    def test_a_press_in_a_test_body_raises_and_a_later_one_raises_again(self) -> None:
        stops = _stop_signals()
        stops._kind = "call"
        for _ in range(2):  # a test that swallowed the first is interrupted by the second
            with pytest.raises(KeyboardInterrupt):
                stops.stop(signal.SIGINT, None)

    def test_a_press_in_a_teardown_waits_for_it_and_no_next_test_starts(self) -> None:
        stops = _stop_signals()
        stops._kind = "teardown"
        stops.stop(signal.SIGINT, None)  # does not raise
        assert stops._pending
        with pytest.raises(KeyboardInterrupt):
            list(stops.pytest_runtest_protocol(SimpleNamespace(), None))  # type: ignore[arg-type]

    def test_a_press_once_pytest_took_the_stop_never_raises(self) -> None:
        stops = _stop_signals()
        stops.acted()
        for kind in ("call", "teardown", "finish", None):
            stops._kind = kind
            stops.stop(signal.SIGINT, None)
            stops.stop(signal.SIGTERM, None)

    def test_a_site_takes_the_forwarded_signal_of_one_press_as_the_same_press(self) -> None:
        stops = _stop_signals(worker=True)
        stops._kind = "call"
        with pytest.raises(KeyboardInterrupt):
            stops.stop(signal.SIGINT, None)  # the terminal's
        stops.stop(signal.SIGTERM, None)  # the orchestrator's forward of that press: nothing
        with pytest.raises(KeyboardInterrupt):
            stops.stop(signal.SIGINT, None)  # a second press

    def test_handlers_and_descriptor_are_given_back_and_a_late_quit_ends_quietly(self) -> None:
        wanted = (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT)
        saved = {s: signal.getsignal(s) for s in wanted}  # this process's own session holds them
        fd = signal.set_wakeup_fd(-1)
        for s in wanted:
            signal.signal(s, signal.SIG_DFL)
        stops = _stop_signals()
        try:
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
        finally:
            for s, handler in saved.items():
                signal.signal(s, handler)
            signal.set_wakeup_fd(fd)

    def test_a_forked_child_gets_the_default_signals_back(self) -> None:
        saved = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        stops = _stop_signals()
        try:
            stops.install()
            read, write = os.pipe()
            pid = os.fork()
            if pid == 0:  # the child
                os.write(write, repr(signal.getsignal(signal.SIGTERM)).encode())
                os._exit(0)
            os.waitpid(pid, 0)
            seen = os.read(read, 100).decode()
            assert "SIG_DFL" in seen, seen
        finally:
            stops.release()
            signal.signal(signal.SIGTERM, saved)


class TestEndingTheRunNow:
    @pytest.fixture(autouse=True)
    def _no_real_exit(self, monkeypatch):
        self.exits: list[int] = []
        monkeypatch.setattr(os, "_exit", self.exits.append)

    def test_every_instrument_is_disconnected_though_one_driver_blocks(self) -> None:
        gate = threading.Event()
        done: list[str] = []
        stops = _stop_signals(
            grace=1.0,
            targets=lambda: {
                "a": gate.wait,
                "b": lambda: done.append("b"),
                "c": lambda: done.append("c"),
            },
            end_run=lambda: done.append("recorded"),
        )
        stops.skip_cleanup(signal.SIGINT, None)
        gate.set()
        assert sorted(done) == ["b", "c", "recorded"]
        assert done[-1] == "recorded"  # recorded after the disconnects
        assert self.exits[0] == 2

    def test_a_blocked_terminal_does_not_stop_the_instruments_or_the_exit(
        self, monkeypatch
    ) -> None:
        gate = threading.Event()
        done: list[str] = []
        stops = _stop_signals(
            targets=lambda: {"a": lambda: done.append("a")}, end_run=lambda: done.append("r")
        )
        monkeypatch.setattr(stops, "_write", lambda text: gate.wait())  # a paused terminal
        started = time.monotonic()
        stops.skip_cleanup(signal.SIGINT, None)
        gate.set()
        assert done == ["a", "r"]
        assert self.exits and time.monotonic() - started < 5

    def test_the_session_is_left_to_the_thread_that_is_closing_it(self) -> None:
        recorded: list[str] = []
        stops = _stop_signals(
            end_run=lambda: recorded.append("r"),
            targets=lambda: {"a": lambda: recorded.append("a")},
        )
        stops.ending.acquire()  # the main thread is closing the session
        stops.skip_cleanup(signal.SIGINT, None)
        assert recorded == ["a"]  # the instrument went; the log was not touched
        assert self.exits == []

    def test_a_forked_child_does_nothing(self) -> None:
        recorded: list[str] = []
        stops = _stop_signals(end_run=lambda: recorded.append("r"))
        stops._pid = -1
        stops.skip_cleanup(signal.SIGINT, None)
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
        started = time.monotonic()

        def watch() -> None:
            while not marker.exists() and time.monotonic() - started < 15:
                time.sleep(0.05)
            seen.append(time.monotonic() - started)
            gate.set()

        threading.Thread(target=watch, daemon=True).start()
        threading.Timer(1.5, os.kill, args=(os.getpid(), signal.SIGQUIT)).start()
        runner = SiteRunner(
            [ResolvedSite(site_index=0)], {0: UUT(serial="A")}, child_grace_seconds=3
        )
        with pytest.raises(KeyboardInterrupt):
            runner.run([sys.executable, "-c", script], on_status=blocked)
        assert seen and seen[0] < 10, "the site was not told while the status print was blocked"


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")
@pytest.mark.parametrize("wrapper", [[], ["uv", "run"]], ids=["plain", "uv_run"])
def test_one_ctrl_typed_in_a_terminal_counts_once(project: Project, wrapper: list[str]) -> None:
    """The character a terminal turns into Ctrl-C, typed once, with and without `uv run`."""
    project.write("test_body.py", _SLOW_TEARDOWN.format(seconds=8))
    launch = wrapper or [sys.executable, "-m"]
    command = [
        *launch, "pytest", str(project.path / "test_body.py"), "-v",
        f"--fixture={project.path / 'fixture.yaml'}",
        f"--station={project.path / 'station.yaml'}",
        f"--uut-serials=SN-{project.tag}-0,SN-{project.tag}-1",
        f"--data-dir={resolve_data_dir()}",
        "-p", "no:cacheprovider", "-p", "no:randomly",
    ]  # fmt: skip
    pid, master = pty.fork()
    if pid == 0:  # the child, on the terminal's slave side
        os.chdir(project.path)
        os.execvpe(command[0], command, {**os.environ, "PYTHONPATH": str(project.path)})
    code = None
    try:
        deadline = time.monotonic() + 120
        while not all((project.path / f"ready_{i}.txt").exists() for i in (0, 1)):
            assert time.monotonic() < deadline, "the sites never got to their test"
            select.select([master], [], [], 0.1)
            try:
                os.read(master, 65536) if select.select([master], [], [], 0)[0] else None
            except OSError:
                break
        os.write(master, b"\x03")
        end = time.monotonic() + 60
        while code is None and time.monotonic() < end:
            if select.select([master], [], [], 0.2)[0]:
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
        os.close(master)
    assert code == 2
    assert (project.path / "cleaned_0.txt").exists()
    assert (project.path / "cleaned_1.txt").exists()
