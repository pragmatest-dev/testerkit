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
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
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
    Path(f"ready_{SIDE}.txt").write_text("x")
    subprocess.run([sys.executable, "-c", "import time; time.sleep(120)"], check=True)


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


def _launch(project: Project, body: str, *extra: str, single: bool = False) -> Launched:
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

    @pytest.fixture
    def per_site(self, project: Project) -> Project:
        project.station({"dmm_left": project.resource("LLL"), "dmm_right": project.resource("RRR")})
        project.write("fakedrv.py", _DRIVERS + _MARK_DISCONNECT)
        project.write("fixture.yaml", _PER_SITE_FIXTURE)
        return project

    @pytest.mark.parametrize("when", ["in_the_step", "in_teardown", "after_ctrl_c"])
    def test_every_site_ends_aborted_within_the_grace(self, per_site: Project, when: str) -> None:
        run = _launch(per_site, _ENDED_BY_QUIT)
        run.wait_for("ready_0.txt", "ready_1.txt")
        if when != "in_the_step":
            run.stop(signal.SIGINT, group=True)  # the step ends and the 60 s teardown starts
            time.sleep(3)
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
        time.sleep(3)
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
            time.sleep(2)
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


class TestStopSignalsAreGivenBack:
    def test_a_session_that_ends_in_a_live_process_leaves_its_handlers_and_descriptor(self) -> None:
        from testerkit.pytest_plugin.hooks import _StopSignals

        wanted = (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT)
        saved = {s: signal.getsignal(s) for s in wanted}  # this process's own session holds them
        fd = signal.set_wakeup_fd(-1)
        for s in wanted:
            signal.signal(s, signal.SIG_DFL)
        signals = _StopSignals(SimpleNamespace())  # type: ignore[arg-type]
        try:
            signals.watch_for_skip()
            assert signal.getsignal(signal.SIGQUIT) == signals.skip_cleanup
            ours = signal.set_wakeup_fd(-1)
            assert ours != -1  # the descriptor was taken
            signal.set_wakeup_fd(ours)  # put it back for release to find
            signals.release()
            assert {s: signal.getsignal(s) for s in wanted} == dict.fromkeys(wanted, signal.SIG_DFL)
            assert signal.set_wakeup_fd(-1) == -1  # nobody holds the descriptor any more
        finally:
            for s, handler in saved.items():
                signal.signal(s, handler)
            signal.set_wakeup_fd(fd)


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
        time.sleep(1)
        run.stop(signal.SIGINT, group=True)
        code = run.finish()
        assert code == 2, run.text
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
