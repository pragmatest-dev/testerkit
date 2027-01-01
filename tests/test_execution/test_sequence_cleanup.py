"""``setup:`` and ``cleanup:``: a pytest run for each way a run can end.

Each test checks the recorded steps and outcomes, the run's outcome, the exit code, and the log
the steps and fixtures write themselves (what really ran, in order). A run that needs no
process of its own (no signal from outside, no second site) runs in this process; the others
start one.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.profile_steps import apply_profile_steps, skip_choices
from testerkit.execution.sequence import load_called
from testerkit.instruments.locks import ResourceMeta, acquire_resource, release_resource
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import SequenceConfig
from testerkit.pytest_plugin.helpers import skipped_finally_warning
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

_DRIVER = """
import os, time

class Dmm:
    def __init__(self, resource=""):
        self.up = False

    def connect(self):
        if os.environ.get("SLOW_CONNECT"):
            open(f"at_connect_{os.environ.get('_TESTERKIT_SITE_INDEX', '0')}", "w").close()
            time.sleep(30)
        self.up = True
        self._log("dmm connect")

    def disconnect(self):
        self._log("dmm disconnect")
        self.up = False

    def reset_mock_state(self): pass

    def read(self):
        assert self.up, "the dmm is disconnected"
        return 1.0

    def slow_read(self):
        time.sleep(3)
        return 99.0

    def _log(self, line):
        with open(f"log_{os.environ.get('_TESTERKIT_SITE_INDEX', '0')}.txt", "a") as handle:
            handle.write(line + "\\n")
"""

_CONFTEST = """
import os, time
def pytest_runtest_logreport(report):
    # a rerun's first attempt is over and torn down: let the holder take the instrument
    if report.outcome == "rerun" and os.path.exists("wait_for_held"):
        end = time.monotonic() + 10
        while not os.path.exists("held") and time.monotonic() < end:
            time.sleep(0.02)
from pathlib import Path
import pytest
from testerkit.prompts import PromptStoppedError, set_prompt_handler

SITE = os.environ.get("_TESTERKIT_SITE_INDEX", "0")

def log(line):
    with open(f"log_{SITE}.txt", "a") as handle:
        handle.write(line + "\\n")

def wait(name, seconds=20):
    Path(f"at_{name}_{SITE}").touch()
    time.sleep(seconds)

@pytest.hookimpl(tryfirst=True)
def pytest_runtestloop():
    Path(f"at_loop_{SITE}").touch()

def _operator(config):
    log(f"asked {config.message}")
    raise PromptStoppedError("the operator pressed Stop")

@pytest.fixture(scope="session", autouse=True)
def operator():
    set_prompt_handler(_operator)
    yield
    set_prompt_handler(None)

@pytest.fixture(scope="session")
def bench():
    log("bench up")
    state = {"up": True}
    yield state
    state["up"] = False
    log("bench down")

@pytest.fixture
def brief():
    time.sleep(0.04)
    yield
    time.sleep(0.04)
    log("brief down")

@pytest.fixture
def broken():
    raise RuntimeError("fixture broke")

@pytest.fixture
def outer():
    yield
    log("outer down")

@pytest.fixture
def slow_up(outer, request):
    if getattr(request.node, "execution_count", 2) >= 2:
        wait("setup")
    yield

@pytest.fixture
def slow_down(outer):
    yield
    wait("teardown", 1.5)
    log("slow_down done")
"""

_TESTS = """
import os, time
import pytest
from pathlib import Path
from conftest import SITE, log, wait

@pytest.fixture(scope="module", autouse=True)
def module_rig():
    log("module up")
    yield
    log("module down")

def act(request, bench, dmm, what="ok", seconds=20.0):
    name = request.node.originalname
    log(f"run {name}")
    assert bench["up"] and dmm.read() == 1.0
    if what == "fail":
        assert False, "it failed"
    if what == "error":
        raise RuntimeError("it broke")
    if what == "wait":
        wait(name, seconds)
        log(f"end {name}")
    if what == "swallow":
        try:
            wait(name, seconds)
        except KeyboardInterrupt:
            log(f"swallowed {name}")
            time.sleep(0.5)
    if what == "flaky" and not Path("flaky").exists():
        Path("flaky").touch()
        assert False, "first attempt"
    if what == "flaky_mark" and not Path("flaky").exists():
        Path("flaky").touch()
        Path(f"at_{name}_{SITE}").touch()
        assert False, "first attempt"
    if what == "slow_read":
        if SITE == "0":
            Path(f"at_{name}_{SITE}").touch()
            dmm.slow_read()
    if what == "exit":
        pytest.exit("the test left", returncode=7)
    if what == "wait0":
        if SITE == "0":
            wait(name, seconds)
        else:
            time.sleep(3)
        log(f"end {name}")

def slowfin(request, bench, seconds=20.0):
    name = request.node.originalname
    log("run " + name)
    try:
        wait(name, seconds)
    finally:
        log("finally start " + name)
        time.sleep(1.5)
        log("finally end " + name)

def quiet(request, bench):
    log("run " + request.node.originalname)

def idle(request, bench):
    log("run " + request.node.originalname)
    wait(request.node.originalname, 1.5)

def act_broken(request, bench, broken): pass
def act_slow_up(request, bench, dmm, slow_up): log("run " + request.node.originalname)
def act_slow_down(request, bench, dmm, slow_down): log("run " + request.node.originalname)
def act_slow_retry(request, bench, dmm, slow_up):
    log("run " + request.node.originalname)
    assert False, "first attempt"
def act_prompt(request, bench, dmm, prompt): prompt("ask")
def act_brief(request, bench, dmm, brief):
    log("run " + request.node.originalname)
    assert dmm.read() == 1.0
    time.sleep(0.04)
"""

# A second file, so a stop has to leave one module's fixtures and enter another's.
_OTHER = """
from conftest import log

def off(request, bench, dmm, what="ok"):
    log(f"run {request.node.originalname}")
    assert bench["up"] and dmm.read() == 1.0
    if what == "error":
        raise RuntimeError("cleanup broke")
    if what == "fail":
        assert False, "cleanup check"
"""


def step(name: str, func: str = "act", **keys: Any) -> str:
    what = keys.pop("what", None)
    if what is not None:
        keys["params"] = "{what: " + what + "}"
    extra = "".join(f", {key}: {value}" for key, value in keys.items())
    file = "test_other.py" if func == "off" else "test_body.py"
    return f"  - {{name: {name}, test: {file}::{func}{extra}}}\n"


def call(name: str, sequence: str, **keys: Any) -> str:
    extra = "".join(f", {key}: {value}" for key, value in keys.items())
    return f"  - {{name: {name}, sequence: {sequence}{extra}}}\n"


OFF = step("off1", "off") + step("off2", "off")


def seq(steps: str, setup: str = "", cleanup: str = OFF, head: str = "") -> str:
    out = head
    for key, text in (("setup", setup), ("steps", steps), ("cleanup", cleanup)):
        if text:
            out += f"{key}:\n{text}"
    return out


class Bench:
    def __init__(self, pytester: pytest.Pytester) -> None:
        self.pytester = pytester
        self.path = path = pytester.path
        self.code: int | None = None
        self.session = str(uuid4())
        self.serial = f"SN-{self.session[:8]}"
        self.proc: subprocess.Popen[bytes] | None = None
        self._arguments: list[str] | None = None
        self._env: dict[str, str] = {}
        self._script: list[tuple[str, Any]] = []
        (path / "sequences").mkdir()
        (path / "conftest.py").write_text(_CONFTEST)
        (path / "test_body.py").write_text(_TESTS)
        (path / "test_other.py").write_text(_OTHER)
        (path / "fakedrv.py").write_text(_DRIVER)
        (path / "station.yaml").write_text(
            "name: Cleanup\ninstruments:\n"
            f"  dmm: {{type: dmm, driver: fakedrv.Dmm, resource_name: 'D-{self.serial}::1'}}\n"
        )
        (path / "fixture.yaml").write_text(
            "connections:\n  v: {instrument_role: dmm, instrument_channel: '1', uut_pin: TP1}\n"
        )

    def start(
        self,
        *args: str,
        sites: int = 1,
        new_group: bool = False,
        env: dict[str, str] | None = None,
        cache: bool = False,
        pipe: bool = False,
        process: bool = False,
        scripted: bool = False,
        crashes: bool = False,
        **files: str,
    ) -> None:
        """Start the run: in this process, where it ends when the call returns, or (``process``,
        and whatever sends it a signal, runs two sites or the like) as a process of its own."""
        for name, text in files.items():
            (self.path / "sequences" / f"{name}.yaml").write_text(textwrap.dedent(text))
        if sites > 1:
            with open(self.path / "fixture.yaml", "a") as handle:
                handle.write("sites: [{name: left}, {name: right}]\n")
        serials = ",".join(f"{self.serial}-{i}" for i in range(sites))
        extra_env = env
        env = {**os.environ, "_TESTERKIT_SESSION_ID": self.session, **(env or {})}
        env["PYTHONPATH"] = os.pathsep.join([str(self.path), env.get("PYTHONPATH", "")])
        env.pop("TESTERKIT_USE_AUTO_ANSWERS", None)
        env.pop("PYTEST_XDIST_WORKER", None)
        arguments = [
            "--sequence=main", *args,
            f"--fixture-definition={self.path / 'fixture.yaml'}",
            f"--station-definition={self.path / 'station.yaml'}",
            f"{'--uut-serial-numbers' if sites > 1 else '--uut-serial-number'}={serials}",
            f"--data-dir={resolve_data_dir()}",
            *([] if cache else ["-p", "no:cacheprovider"]), "-p", "no:randomly",
        ]  # fmt: skip
        if scripted:  # runs in this process, in finish(), with the presses of the test
            self._arguments, self._env = arguments, extra_env or {}
            self._script = []
            return
        if not (process or sites > 1 or new_group or pipe or extra_env):
            self._run_here(arguments, {}, crashes)
            return
        self.out = open(self.path / "out.txt", "w+")  # noqa: SIM115
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "pytest", *arguments],
            stdout=subprocess.PIPE if pipe else self.out,
            stderr=self.out if pipe else subprocess.STDOUT, stdin=subprocess.DEVNULL,
            cwd=self.path, env=env, start_new_session=new_group,
        )  # fmt: skip

    def _run_here(self, arguments: list[str], env: dict[str, str], crashes: bool = False) -> None:
        with pytest.MonkeyPatch.context() as once:
            once.setenv("_TESTERKIT_SESSION_ID", self.session)
            once.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
            for key, value in env.items():
                once.setenv(key, value)
            # The suite's own session holds the stop signals; the inner run takes them as it
            # would in a process of its own, and the suite's are put back after it.
            held = {num: signal.getsignal(num) for num in (signal.SIGINT, signal.SIGTERM)}
            for num in held:
                signal.signal(num, signal.SIG_DFL)
            try:
                result = run_pytest(self.pytester, *arguments, crashes=crashes)
            except KeyboardInterrupt:  # pytester passes on a plain stop of the run it ran
                self.code = int(pytest.ExitCode.INTERRUPTED)
                (self.path / "out.txt").write_text("KeyboardInterrupt (before the first step)\n")
                return
            finally:
                for num, handler in held.items():
                    signal.signal(num, handler)
        self.code = int(result.ret)
        (self.path / "out.txt").write_text(f"{result.stdout.str()}\n{result.stderr.str()}")

    def _play(self, done: threading.Event) -> None:
        """The test's presses, in order, against the run that is going on in this process."""
        for kind, value in self._script:
            deadline = time.monotonic() + 60
            if kind in ("marker", "log"):
                while not done.is_set() and time.monotonic() < deadline:
                    if kind == "log" and self.log():
                        break
                    if kind == "marker" and (self.path / str(value)).exists():
                        break
                    time.sleep(0.005)
            elif kind == "sleep":
                done.wait(float(value))
            elif kind == "press" and not done.is_set():
                os.kill(os.getpid(), int(value))
            if done.is_set():
                return

    def reached_file(self, name: str) -> None:
        self._script.append(("marker", name))

    def reached_log(self) -> None:
        self._script.append(("log", ""))

    def wait(self, seconds: float) -> None:
        self._script.append(("sleep", seconds))

    def reached(self, name: str, site: int = 0) -> None:
        if self._arguments is not None:
            self._script.append(("marker", f"at_{name}_{site}"))
            return
        assert self.proc is not None
        deadline = time.monotonic() + 60
        while not (self.path / f"at_{name}_{site}").exists():
            about = f"code={self.proc.poll()} logs={[self.log(0), self.log(1)]}\n{self.text()}"
            assert self.proc.poll() is None, about
            assert time.monotonic() < deadline, about
            time.sleep(0.02)

    def send(self, signum: int, *, group: bool = False) -> None:
        if self._arguments is not None:
            self._script.append(("press", signum))
            return
        assert self.proc is not None
        if group:
            os.killpg(self.proc.pid, signum)
        else:
            os.kill(self.proc.pid, signum)

    def text(self) -> str:
        return (self.path / "out.txt").read_text()

    def log(self, site: int = 0) -> list[str]:
        file = self.path / f"log_{site}.txt"
        return file.read_text().splitlines() if file.exists() else []

    def finish(self) -> int:
        if self._arguments is not None and self.code is None:
            done = threading.Event()
            player = threading.Thread(target=self._play, args=(done,), daemon=True)
            player.start()
            try:
                self._run_here(self._arguments, self._env)
            finally:
                done.set()
                player.join(timeout=5)
        if self.proc is None:
            assert self.code is not None
            return self.code
        try:
            return self.proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)
            pytest.fail(f"the run hung:\n{self.text()}")
        finally:
            self.out.close()

    def records(self, sites: int = 1) -> dict[int, tuple[str | None, list[tuple[str, Any]]]]:
        """Each site's run outcome and its steps as (path, outcome), in order."""
        runs_q, steps_q = RunsQuery(), StepsQuery()
        try:
            deadline = time.monotonic() + 15
            while True:
                runs = runs_q.list_for_session(self.session, include_incomplete=True)
                if len(runs) >= sites and all(r.ended_at is not None for r in runs):
                    break
                about = [(r.site_index, r.outcome, r.ended_at) for r in runs]
                if time.monotonic() > deadline:
                    logs = [self.log(site) for site in range(sites)]
                    pytest.fail(f"runs not ended: {about}\nlogs={logs}\n{self.text()}")
                time.sleep(0.1)
            assert len(runs) == sites, runs
            out = {}
            for run in runs:
                rows = steps_q.list_for_run(str(run.run_id), include_incomplete=True)
                out[run.site_index or 0] = (
                    run.outcome,
                    [(r.step_path or "", r.outcome) for r in rows],
                )
            return out
        finally:
            runs_q.close()
            steps_q.close()

    def run_message(self) -> str | None:
        runs_q = RunsQuery()
        try:
            deadline = time.monotonic() + 15
            while True:
                runs = runs_q.list_for_session(self.session, include_incomplete=True)
                if len(runs) == 1 and runs[0].ended_at is not None:
                    return runs[0].message
                assert time.monotonic() < deadline, f"the run did not end: {runs}"
                time.sleep(0.1)
        finally:
            runs_q.close()

    def check(self, code: int, outcome: str, **steps: str | None) -> list[str]:
        """The run ended with *code* and *outcome*, and recorded exactly *steps* (``__`` is
        ``/``); the bench was still up for cleanup and went down once, after it. Returns the log."""
        got = self.finish()
        text = self.text()
        run_outcome, rows = self.records()[0]
        seen = dict(rows)
        wanted = {name.replace("__", "/"): value for name, value in steps.items()}
        log = self.log()
        about = f"log={log}\nrows={rows}\nrun={run_outcome} exit={got}\n{text}"
        assert seen == wanted, about
        assert (run_outcome, got) == (outcome, code), about
        assert "INTERNALERROR" not in text, about
        assert log.count("bench up") == log.count("bench down"), about
        assert log.count("dmm connect") == log.count("dmm disconnect") == 1, about
        assert log.count("module up") == log.count("module down"), about
        if "bench up" in log:
            last_run = max(i for i, line in enumerate(log) if line.startswith(("run", "bench up")))
            assert log.index("bench down") > last_run, about
            assert log.count("bench up") == 1, about
        return log


@pytest.fixture
def bench(pytester: pytest.Pytester) -> Any:
    made = Bench(pytester)
    yield made
    if made.proc is not None and made.proc.poll() is None:
        made.proc.kill()
        made.proc.wait(timeout=5)


A_B = step("a") + step("b")
ON = step("pwr")


def test_normal_end(bench: Bench) -> None:
    bench.start(main=seq(A_B, ON))
    bench.check(0, "passed", pwr="passed", a="passed", b="passed", off1="passed", off2="passed")


def test_setup_step_fails(bench: Bench) -> None:
    bench.start(main=seq(A_B, step("pwr", what="fail") + step("pwr2")))
    bench.check(
        1, "failed", pwr="failed", pwr2="skipped", a="skipped", b="skipped",
        off1="passed", off2="passed",
    )  # fmt: skip


def test_setup_steps_fixture_fails(bench: Bench) -> None:
    bench.start(main=seq(A_B, step("pwr", "act_broken")))
    bench.check(1, "errored", pwr="errored", a="skipped", b="skipped", off1="passed", off2="passed")


def test_main_step_fails_continue(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="fail") + step("b")))
    bench.check(1, "failed", a="failed", b="passed", off1="passed", off2="passed")


def test_main_step_fails_stop(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="fail", on_fail="stop") + step("b")))
    log = bench.check(1, "failed", a="failed", b=None, off1="passed", off2="passed")
    assert log.index("module down") < log.index("run off1")


@pytest.mark.parametrize("flag", ["-x", "--maxfail=2"])
def test_maxfail(bench: Bench, flag: str) -> None:
    bench.start(
        flag, main=seq(step("a", what="fail") + step("b", what="fail") + step("c", what="fail"))
    )
    second = None if flag == "-x" else "failed"
    bench.check(1, "failed", a="failed", b=second, c=None, off1="passed", off2="passed")
    assert "stopping after" in bench.text()


def test_x_when_setup_fails(bench: Bench) -> None:
    bench.start("-x", main=seq(A_B, step("pwr", "act_broken")))
    bench.check(1, "errored", pwr="errored", a=None, b=None, off1="passed", off2="passed")


@pytest.mark.parametrize("retry", [False, True])
def test_operator_stop(bench: Bench, retry: bool) -> None:
    keys = {"prompts": "{ask: {message: hi, prompt_type: confirm}}"}
    if retry:
        keys["retry"] = "{max_retries: 1}"
    bench.start(main=seq(step("a", "act_prompt", **keys) + step("b")))
    log = bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")
    assert log.count("asked hi") == 1


def test_operator_stop_at_a_prompt_step(bench: Bench) -> None:
    ask = "  - {name: ask, prompt: {message: hi, prompt_type: confirm}}\n"
    bench.start(main=seq(step("a") + ask + step("b")))
    bench.check(2, "terminated", a="passed", ask="terminated", b=None, off1="passed", off2="passed")


SIGNALS = pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])


SLOW_OFF = step("off1", params="{what: wait, seconds: 2}") + step("off2", "off")


@pytest.mark.parametrize("flag", ["-v", "-x"])
def test_cleanup_step_fails(bench: Bench, flag: str) -> None:
    cleanup = step("off1", "off", what="error") + step("off2", "off")
    bench.start(flag, main=seq(A_B, cleanup=cleanup))
    bench.check(1, "errored", a="passed", b="passed", off1="errored", off2="passed")


def test_one_step_selected(bench: Bench) -> None:
    bench.start("-k", "b", main=seq(step("a") + step("b") + step("c"), ON))
    bench.check(
        0, "passed", pwr="passed", a="skipped", b="passed", c="skipped",
        off1="passed", off2="passed",
    )  # fmt: skip


def test_one_step_selected_by_path(bench: Bench) -> None:
    other = "  - {name: b, test: test_other.py::off}\n"
    bench.start("test_other.py::off", main=seq(step("a") + other, ON, cleanup=step("off1")))
    bench.check(0, "passed", pwr="passed", a="skipped", b="passed", off1="passed")


def test_nothing_selected_runs_nothing(bench: Bench) -> None:
    bench.start("-k", "nope", main=seq(A_B, ON))
    assert bench.finish() == 5, bench.text()
    assert not [line for line in bench.log() if line.startswith("run")]


CHILD_OFF = step("coff", "off")


def test_called_sequence_stops(bench: Bench) -> None:
    child = seq(step("c1", what="fail", on_fail="stop") + step("c2"), step("cpwr"), CHILD_OFF)
    bench.start(main=seq(call("kid", "child") + step("b"), ON), child=child)
    bench.check(
        1, "failed", pwr="passed", kid="failed", kid__cpwr="passed", kid__c1="failed",
        kid__c2=None, kid__coff="passed", b="passed", off1="passed", off2="passed",
    )  # fmt: skip


def test_called_sequence_stops_its_caller(bench: Bench) -> None:
    child = seq(step("c1", what="fail", on_fail="stop") + step("c2"), "", CHILD_OFF)
    main = seq(call("kid", "child", on_fail="stop") + step("b") + call("kid2", "child"))
    bench.start(main=main, child=child)
    log = bench.check(
        1, "failed", kid="failed", kid__c1="failed", kid__c2=None, kid__coff="passed", b=None,
        kid2=None, kid2__c1=None, kid2__c2=None, kid2__coff=None, off1="passed", off2="passed",
    )  # fmt: skip
    assert log.index("run coff") < log.index("run off1")


def test_call_in_cleanup_after_a_stop(bench: Bench) -> None:
    child = seq(step("c1", what="fail", on_fail="stop") + step("c2"), "", CHILD_OFF)
    cleanup = call("kid", "child") + step("off2", "off")
    bench.start(
        main=seq(step("a", what="fail", on_fail="stop") + step("b"), "", cleanup), child=child
    )
    bench.check(
        1, "failed", a="failed", b=None, kid="failed", kid__c1="failed", kid__c2=None,
        kid__coff="passed", off2="passed",
    )  # fmt: skip


def test_call_in_setup_fails(bench: Bench) -> None:
    child = seq(step("c1", what="fail") + step("c2"), "", CHILD_OFF)
    bench.start(main=seq(step("a"), call("kid", "child")), child=child)
    bench.check(
        1, "failed", kid="failed", kid__c1="failed", kid__c2="passed", kid__coff="passed",
        a="skipped", off1="passed", off2="passed",
    )  # fmt: skip


def test_sequence_sweep_stopped_in_its_first_pass(bench: Bench) -> None:
    main = seq(
        step("a", what="fail", on_fail="stop"), ON, head="params: {v: 1}\nsweeps: [{v: [1, 2]}]\n"
    )
    bench.start(main=main)
    assert bench.finish() == 1, bench.text()
    ran = [line for line in bench.log() if line.startswith("run")]
    assert ran == ["run pwr", "run a", "run off1", "run off2"], bench.text()


def test_rerun_passes(bench: Bench) -> None:
    flaky = step("a", what="flaky", retry="{max_retries: 1}", on_fail="stop")
    bench.start(main=seq(flaky + step("b")))
    log = bench.check(0, "passed", a="passed", b="passed", off1="passed", off2="passed")
    assert log.count("run a") == 2


def test_rerun_in_cleanup_after_a_stop(bench: Bench) -> None:
    cleanup = step("off1", what="flaky", retry="{max_retries: 1}") + step("off2", "off")
    bench.start("-x", main=seq(step("a", what="fail") + step("b"), cleanup=cleanup))
    log = bench.check(1, "failed", a="failed", b=None, off1="passed", off2="passed")
    assert log.count("run off1") == 2


def test_reruns_run_out_then_stop(bench: Bench) -> None:
    bad = step("a", what="fail", retry="{max_retries: 1}", on_fail="stop")
    bench.start(main=seq(bad + step("b")))
    log = bench.check(1, "failed", a="failed", b=None, off1="passed", off2="passed")
    assert log.count("run a") == 2


def test_operator_stop_at_a_prompt_in_cleanup(bench: Bench) -> None:
    ask = "  - {name: ask, prompt: {message: hi, prompt_type: confirm}}\n"
    bench.start(main=seq(step("a"), cleanup=ask + step("off2", "off")))
    bench.check(2, "terminated", a="passed", ask="terminated", off2="passed")


def test_setup_and_cleanup_run_on_every_pass_of_a_sequence_sweep(bench: Bench) -> None:
    main = seq(step("a"), ON, head="params: {v: 1}\nsweeps: [{v: [1, 2]}]\n")
    bench.start(main=main)
    assert bench.finish() == 0, bench.text()
    ran = [line for line in bench.log() if line.startswith("run")]
    assert ran == ["run pwr", "run a", "run off1", "run off2"] * 2, ran


def test_an_instrument_only_cleanup_uses_is_connected_until_cleanup_ends(bench: Bench) -> None:
    bench.start(main=seq(step("a", "quiet")))
    log = bench.check(0, "passed", a="done", off1="passed", off2="passed")
    assert log.index("dmm connect") < log.index("run a") < log.index("run off1")
    assert log.index("run off2") < log.index("dmm disconnect")


def test_a_cleanup_action_runs_after_a_stop_and_is_done(bench: Bench) -> None:
    off = "  - {name: off1, action: test_body.py::quiet}\n"
    bench.start("-x", main=seq(step("a", what="fail") + step("b"), cleanup=off))
    bench.check(1, "failed", a="failed", b=None, off1="done")


@pytest.mark.parametrize(
    ("key", "text"),
    [("on_fail: stop", "every cleanup step runs"), ("requires: [a]", "every cleanup step runs")],
)
def test_a_cleanup_step_that_stops_or_waits_is_refused_before_anything_runs(
    bench: Bench, key: str, text: str
) -> None:
    cleanup = f"  - {{name: off1, test: test_other.py::off, {key}}}\n"
    bench.start(main=seq(step("a"), cleanup=cleanup))
    code = bench.finish()
    assert code != 0 and text in bench.text(), bench.text()
    assert not bench.log(), bench.log()


def test_skip_on_a_setup_and_a_cleanup_step_skips_them(bench: Bench) -> None:
    setup = step("pwr", skip="'no pwr'") + step("pwr2")
    cleanup = step("off1", "off", skip="'not now'") + step("off2", "off")
    bench.start(main=seq(step("a"), setup, cleanup))
    log = bench.check(
        0, "passed", pwr="skipped", pwr2="passed", a="passed", off1="skipped", off2="passed"
    )
    assert "run pwr" not in log and "run off1" not in log, log


def test_a_profile_skip_reaches_a_setup_and_a_cleanup_step() -> None:
    sequence = SequenceConfig.model_validate(
        {
            "id": "main",
            "setup": [{"name": "pwr", "test": "t.py::t"}],
            "steps": [{"name": "a", "test": "t.py::t"}],
            "cleanup": [{"name": "off1", "test": "t.py::t"}],
        }
    )
    profile = ProfileConfig.model_validate(
        {"sequence": "main", "steps": {"pwr": {"skip": "no power"}, "off1": {"skip": True}}}
    )
    applied = apply_profile_steps(sequence, profile, name="p")
    choices = skip_choices("p", profile, applied, Path("main.yaml"), load_called)
    assert {path for path, choice in choices.items() if choice.skips} == {"pwr", "off1"}


def _again(bench: Bench, *args: str, main: str) -> None:
    """Start the same bench again as a new run, with pytest's cache on."""
    bench.session = str(uuid4())
    bench.start(*args, cache=True, main=main)


@pytest.mark.parametrize("failing", ["b", "off2"])
def test_last_failed_still_runs_setup_and_cleanup(bench: Bench, failing: str) -> None:
    main = seq(
        step("a") + step("b", what="fail" if failing == "b" else "ok") + step("c"),
        ON,
        step("off1", "off") + step("off2", "off", what="error" if failing == "off2" else "ok"),
    )
    bench.start(cache=True, main=main)
    bench.finish()
    first = len(bench.log())
    _again(bench, "--lf", main=main)
    bench.finish()
    ran = [line for line in bench.log()[first:] if line.startswith("run")]
    assert ran, bench.text()
    assert ran[0] == "run pwr" and ran[-2:] == ["run off1", "run off2"], ran
    assert f"run {failing}" in ran and "run a" not in ran and "run c" not in ran, ran


@pytest.mark.parametrize("failing", ["b", "off2"])
def test_failed_first_keeps_the_file_order(bench: Bench, failing: str) -> None:
    main = seq(
        step("a") + step("b", what="fail" if failing == "b" else "ok") + step("c"),
        ON,
        step("off1", "off") + step("off2", "off", what="error" if failing == "off2" else "ok"),
    )
    bench.start(cache=True, main=main)
    bench.finish()
    first = len(bench.log())
    _again(bench, "--ff", main=main)
    bench.finish()
    ran = [line for line in bench.log()[first:] if line.startswith("run")]
    assert ran == ["run pwr", "run a", "run b", "run c", "run off1", "run off2"], ran


def test_a_failing_call_in_cleanup_does_not_stop_a_swept_sequence(bench: Bench) -> None:
    child = seq(step("c1", what="fail") + step("c2"), "", CHILD_OFF)
    main = seq(
        step("a"),
        cleanup=call("kid", "child") + step("off2", "off"),
        head="on_fail: stop\nparams: {w: 1}\nsweeps: [{w: [1, 2]}]\n",
    )
    bench.start(main=main, child=child)
    bench.finish()
    assert bench.log().count("run off2") == 2, bench.log()


_SWALLOW = """
import time
from pathlib import Path
from conftest import log

def eat(bench, dmm):
    log('run eat')
    Path('at_eat_0').touch()
    try:
        time.sleep(20)
    except BaseException:
        log('ate')
"""


def _broken_cleanup(which: str) -> str:
    return {
        "error": step("off1", "off", what="error") + step("off2", "off"),
        "fail": step("off1", "off") + step("off2", "off", what="fail"),
        "both": step("off1", "off", what="error") + step("off2", "off", what="fail"),
        "clean": OFF,
    }[which]


def test_a_broken_cleanup_with_no_stop_is_errored_and_printed(bench: Bench) -> None:
    bench.start(main=seq(step("a"), cleanup=_broken_cleanup("error")))
    bench.finish()
    run_outcome, _ = bench.records()[0]
    assert run_outcome == "errored", run_outcome
    assert "cleanup step 'off1' errored" in (bench.run_message() or "")
    assert "cleanup did not finish cleanly" in bench.text()


def test_a_crash_after_a_cleanup_step_runs_the_next_ones_and_reads_errored(bench: Bench) -> None:
    with open(bench.path / "conftest.py", "a") as handle:
        handle.write(
            "\ndef pytest_runtest_logfinish(nodeid):\n"
            "    if nodeid.endswith('::off1'):\n        raise RuntimeError('plugin bug')\n"
        )
    bench.start(main=seq(step("a")), crashes=True)
    bench.finish()
    assert "run off2" in bench.log(), bench.log()
    assert bench.records()[0][0] == "errored"


def test_a_cleanup_step_that_passes_on_retry_is_not_named(bench: Bench) -> None:
    cleanup = step("off1", what="flaky", retry="{max_retries: 1}") + step("off2", "off")
    bench.start(main=seq(step("a"), cleanup=cleanup))
    bench.check(0, "passed", a="passed", off1="passed", off2="passed")
    assert bench.run_message() is None
    assert "cleanup did not finish cleanly" not in bench.text()


def test_a_stop_at_a_prompt_in_cleanup_is_not_a_broken_step(bench: Bench) -> None:
    ask = "  - {name: ask, prompt: {message: hi, prompt_type: confirm}}\n"
    bench.start(main=seq(step("a"), cleanup=ask + step("off2", "off")))
    bench.finish()
    message = bench.run_message() or ""
    assert "cleanup step" not in message, message
    assert "cleanup did not finish cleanly" not in bench.text()


def test_a_broken_cleanup_step_of_a_sweep_is_named_once_and_by_its_path(bench: Bench) -> None:
    child = seq(step("c1"), "", step("off2", "off", what="error"))
    main = seq(
        step("a"),
        cleanup=call("kid", "child") + step("off2", "off", what="error"),
        head="params: {w: 1}\nsweeps: [{w: [1, 2]}]\n",
    )
    bench.start(main=main, child=child)
    bench.finish()
    message = bench.run_message() or ""
    assert message.count("cleanup step 'off2' errored") == 1, message
    assert message.count("cleanup step 'kid/off2' errored") == 1, message


_BAD_TEARDOWN = """
import pytest
from conftest import log

@pytest.fixture
def bad():
    yield
    raise RuntimeError('teardown broke')

def t(bench, dmm, bad):
    log('run ' + 'last')
"""


def test_the_last_cleanup_step_breaking_in_its_teardown_counts(bench: Bench) -> None:
    (bench.path / "test_td.py").write_text(_BAD_TEARDOWN)
    bench.start(
        main=seq(step("a"), cleanup=step("off1", "off") + "  - {name: last, test: test_td.py::t}\n")
    )
    bench.finish()
    run_outcome, _ = bench.records()[0]
    assert run_outcome == "errored", run_outcome
    assert "cleanup step 'last' errored" in (bench.run_message() or "")
    assert "cleanup did not finish cleanly" in bench.text()


def test_an_item_a_conftest_added_does_not_break_narrowing(bench: Bench) -> None:
    with open(bench.path / "conftest.py", "a") as handle:
        handle.write(
            "\nclass Extra(pytest.Item):\n    def runtest(self): pass\n"
            "def pytest_collection_modifyitems(session, items):\n"
            "    items.append(Extra.from_parent(session, name='extra'))\n"
        )
    bench.start("-k", "a or extra", main=seq(A_B, ON))
    bench.finish()
    assert "INTERNALERROR" not in bench.text(), bench.text()


def test_the_action_warning_follows_the_users_filters(bench: Bench) -> None:
    off = "  - {name: off1, action: test_other.py::off}\n"
    ignore = "ignore::testerkit.config_errors.ConfigWarning"
    bench.start("-W", ignore, main=seq(step("a"), cleanup=off))
    bench.finish()
    assert "judged" not in bench.text(), bench.text()


# --- the stop handlers and the sequence's cleanup together ---


def _until(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not done():
        assert time.monotonic() < deadline
        time.sleep(0.05)


SECTIONS = pytest.mark.parametrize("section", ["setup", "main", "cleanup"])


def _waiting_in(section: str, cleanup: str = OFF) -> tuple[str, str]:
    """A sequence that waits in a *section* step: its main text and the step to wait in."""
    if section == "setup":
        return seq(A_B, step("pwr", what="wait"), cleanup), "pwr"
    if section == "main":
        return seq(step("a", what="wait") + step("b"), ON, cleanup), "a"
    return seq(
        step("a"), cleanup=step("off1", params="{what: wait, seconds: 20}") + step("off2", "off")
    ), "off1"


# --- a test is interrupted once; its finally finishes; then the run stops ---


def _slow_finally(section: str) -> tuple[str, str]:
    """A sequence whose *section* step has a slow ``finally:``; the step to press during."""
    fin = step("fin", "slowfin")
    short = step("fin", "slowfin", params="{seconds: 2}")
    if section == "setup":
        return seq(A_B, fin), "fin"
    if section == "main":
        return seq(fin + step("b"), ON), "fin"
    return seq(step("a"), cleanup=short + step("off1", "off") + step("off2", "off")), "fin"


class _Holder:
    """Another holder of the bench's instrument: a thread of this test that takes its lock (a
    different holder than the run's, so the run waits for it) and gives it back after a while."""

    def __init__(self, bench: Bench, seconds: float, after: str | None) -> None:
        self._bench = bench
        self._key = f"D-{bench.serial}::1"
        self._mark = bench.path / "held"
        self._after = bench.path / after if after else None
        self._seconds = seconds
        self._stop = threading.Event()
        self._meta = ResourceMeta.model_validate(
            {
                "role": "dmm",
                "station_definition": "x",
                "resource": self._key,
                "pid": 1,
                "session_id": uuid4(),
                "acquired_at": "2026-01-01T00:00:00Z",
                "run_id": "other-run",
            }
        )
        self._thread = threading.Thread(target=self._hold, daemon=True)
        self._thread.start()

    def _hold(self) -> None:
        if self._after is not None:  # a step is running: take the instrument once it is free
            while not self._after.exists() and not self._stop.is_set():
                time.sleep(0.02)
        while not self._stop.is_set():
            try:
                lock = acquire_resource(self._key, self._meta, timeout=0)
                break
            except Exception:
                time.sleep(0.02)
        else:
            return
        self._mark.write_text("\n".join(self._bench.log()))  # what had run by then
        self._stop.wait(self._seconds)
        release_resource(self._key, lock)

    def terminate(self) -> None:
        self._stop.set()

    def wait(self) -> None:
        self._thread.join(timeout=30)


def _holder(bench: Bench, seconds: float, after: str | None = None) -> _Holder:
    holder = _Holder(bench, seconds, after)
    if after is None:
        deadline = time.monotonic() + 30
        while not holder._mark.exists():
            assert time.monotonic() < deadline
            time.sleep(0.02)
    return holder


@SIGNALS
def test_signal_in_body(bench: Bench, signum: int) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b")), scripted=True)
    bench.reached("a")
    bench.send(signum)
    log = bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")
    assert "end a" not in log


@SIGNALS
def test_signal_in_fixture_setup(bench: Bench, signum: int) -> None:
    bench.start(main=seq(step("a", "act_slow_up") + step("b")), scripted=True)
    bench.reached("setup")
    bench.send(signum)
    log = bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")
    assert log.index("outer down") < log.index("run off1")


@SIGNALS
def test_signal_in_teardown(bench: Bench, signum: int) -> None:
    bench.start(main=seq(step("a", "act_slow_down") + step("b")), scripted=True)
    bench.reached("teardown")
    bench.send(signum)
    log = bench.check(2, "terminated", a="done", b=None, off1="passed", off2="passed")
    assert log.index("slow_down done") < log.index("outer down") < log.index("run off1")


def test_signal_in_setup_step(bench: Bench) -> None:
    bench.start(main=seq(A_B, step("pwr", what="wait")), scripted=True)
    bench.reached("pwr")
    bench.send(signal.SIGINT)
    bench.check(2, "terminated", pwr="terminated", a=None, b=None, off1="passed", off2="passed")


def test_a_further_ctrl_c_in_cleanup_skips_nothing_and_says_what_runs(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=SLOW_OFF), scripted=True)
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.reached("off1")
    for _ in range(3):
        bench.send(signal.SIGINT)
        bench.wait(0.1)
    log = bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")
    assert "end off1" in log
    assert bench.text().count("cleanup is finishing; now running step 'off1'") == 3, bench.text()


def test_first_sigint_in_cleanup_skips_nothing(bench: Bench) -> None:
    bench.start(main=seq(A_B, cleanup=SLOW_OFF), scripted=True)
    bench.reached("off1")
    bench.send(signal.SIGINT)
    log = bench.check(2, "terminated", a="passed", b="passed", off1="passed", off2="passed")
    assert "end off1" in log


def test_sigint_then_sigterm_is_one_stop(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=SLOW_OFF), scripted=True)
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.reached("off1")
    bench.send(signal.SIGTERM)
    bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")


def test_sigint_in_the_last_teardown(bench: Bench) -> None:
    bench.start(main=seq(step("a"), cleanup=step("off1", "act_slow_down")), scripted=True)
    bench.reached("teardown")
    bench.send(signal.SIGINT)
    bench.check(2, "terminated", a="passed", off1="done")


@pytest.mark.parametrize("how", ["sigint", "-x"])
def test_caller_stopped_inside_a_call(bench: Bench, how: str) -> None:
    what = "wait" if how == "sigint" else "fail"
    child = seq(step("c1", what=what) + step("c2"), "", CHILD_OFF)
    flags = ["-x"] if how == "-x" else []
    bench.start(*flags, main=seq(call("kid", "child") + step("b")), child=child, scripted=True)
    if how == "sigint":
        bench.reached("c1")
        bench.send(signal.SIGINT)
    ended = "terminated" if how == "sigint" else "failed"
    bench.check(
        2 if how == "sigint" else 1, ended, kid=ended, kid__c1=ended, kid__c2=None,
        kid__coff="passed", b=None, off1="passed", off2="passed",
    )  # fmt: skip


def test_signal_in_a_reruns_setup(bench: Bench) -> None:
    bench.start(
        main=seq(step("a", "act_slow_retry", retry="{max_retries: 1}") + step("b")), scripted=True
    )
    bench.reached("setup")
    bench.send(signal.SIGINT)
    assert bench.finish() == 2, bench.text()
    outcome, rows = bench.records()[0]
    assert outcome == "terminated", (rows, bench.text())
    log = bench.log()
    assert log.index("run off2") < log.index("bench down") < log.index("dmm disconnect"), log
    assert log.count("bench down") == log.count("bench up") == 1, log
    assert log.count("module down") == log.count("module up"), log


def test_stepwise_ends_the_run_aborted_without_cleanup(bench: Bench) -> None:
    """``--stepwise`` stops pytest's loop at once (like ``pytest.exit()``): no cleanup runs."""
    bench.start("--sw", cache=True, main=seq(step("a", what="fail") + step("b"), ON, OFF))
    bench.finish()
    assert bench.records()[0][0] == "aborted", bench.text()
    assert "run off1" not in bench.log() and "run b" not in bench.log(), bench.log()


def test_pytest_exit_in_body_ends_the_run_aborted_without_cleanup(bench: Bench) -> None:
    """``pytest.exit()`` ends pytest's loop at once, as no stop of TesterKit's does: the cleanup
    steps cannot run, and the run says so."""
    bench.start(main=seq(step("a", what="exit") + step("b")), scripted=True)
    bench.finish()
    outcome, rows = bench.records()[0]
    assert outcome == "aborted", (outcome, rows, bench.text())
    assert "run off1" not in bench.log() and "run off2" not in bench.log(), bench.log()
    assert bench.code == 7


def test_no_cleanup_list_is_unchanged(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=""), scripted=True)
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.check(2, "terminated", a="terminated", b=None)


@pytest.mark.parametrize("trial", range(4))
def test_sigint_at_any_moment(bench: Bench, trial: int) -> None:
    """One Ctrl-C at 4 moments spread over the run: cleanup runs whenever a step had started."""
    steps = "".join(step(name, "act_brief") for name in "abcde")
    bench.start(main=seq(steps, step("pwr", "act_brief")), scripted=True)
    bench.reached_log()
    bench.wait(trial * 0.06)
    bench.send(signal.SIGINT)
    code = bench.finish()
    log = bench.log()
    about = f"{code} log={log}\n{bench.text()}"
    assert "INTERNALERROR" not in bench.text(), about
    if not any(line.startswith("run") for line in log):
        return  # stopped before step 1 began: nothing was set up, so nothing is cleaned up
    # A fixture that Ctrl-C interrupts while it starts starts again for the cleanup (#372).
    interrupted = log.count("bench up") - log.count("bench down")
    assert log.count("dmm disconnect") == 1 and interrupted in (0, 1), about
    outcome, rows = bench.records()[0]
    about = f"{outcome} {rows} {about}"
    assert dict(rows)["off1"] == dict(rows)["off2"] == "passed", about
    assert log.index("run off2") < log.index("bench down") < log.index("dmm disconnect"), about
    ran = sum(line.startswith("run") and "off" not in line for line in log)
    assert log.count("brief down") in (ran, ran + 1), about
    if code in (0, -signal.SIGINT):  # it came as the finished run's process was exiting
        assert outcome == "passed", about
    else:
        assert code == 2, about


@pytest.mark.parametrize("trial", range(3))
def test_further_sigints_at_any_moment_skip_no_cleanup(bench: Bench, trial: int) -> None:
    """More Ctrl-C at 3 moments after the first: every cleanup step still runs."""
    cleanup = "".join(step(name, "act_brief") for name in ("off1", "off2", "off3"))
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=cleanup), scripted=True)
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.wait(0.005 + trial * 0.06)
    for _ in range(3):
        bench.send(signal.SIGINT)
        bench.wait(0.01)
    code = bench.finish()
    outcome, rows = bench.records()[0]
    log = bench.log()
    about = f"{code} {outcome} {rows}\nlog={log}\n{bench.text()}"
    assert outcome == "terminated", about
    assert dict(rows)["off1"] == dict(rows)["off2"] == dict(rows)["off3"] == "passed", about
    assert code in (2, -signal.SIGINT), about
    assert log.count("bench down") == 1 and log.count("dmm disconnect") == 1, about
    assert "INTERNALERROR" not in bench.text(), about


def test_a_stop_before_the_first_step_starts_runs_no_cleanup(bench: Bench) -> None:
    bench.start(env={"SLOW_CONNECT": "1"}, main=seq(A_B, ON), scripted=True)
    bench.reached("connect")
    bench.send(signal.SIGINT)
    assert bench.finish() == 2, bench.text()
    log = bench.log()
    assert not [line for line in log if line.startswith("run")], log
    assert "INTERNALERROR" not in bench.text()


def test_a_stop_while_step_one_waits_for_its_instrument_runs_no_cleanup(bench: Bench) -> None:
    holder = _holder(bench, 25)
    try:
        bench.start(main=seq(A_B, ON), scripted=True)
        bench.reached("loop")
        bench.wait(1.5)  # the first step is waiting for the instrument the holder has
        bench.send(signal.SIGINT)
        code = bench.finish()
        assert code == 2, bench.text()
        assert not [line for line in bench.log() if line.startswith("run")], bench.log()
    finally:
        holder.terminate()
        holder.wait()


def test_a_stop_while_a_later_step_waits_for_its_instrument_runs_cleanup(bench: Bench) -> None:
    holder = _holder(bench, 8, after="at_a_0")
    try:
        bench.start(main=seq(step("a", "idle") + step("b")), scripted=True)
        bench.reached("a")
        bench.reached_file("held")
        bench.wait(2.5)  # step a is over; step b waits for the instrument the holder has
        bench.send(signal.SIGINT)
        assert bench.finish() == 2, bench.text()
        log = bench.log()
        assert "run off1" in log and "run off2" in log and "run b" not in log, log
        run_outcome, rows = bench.records()[0]
        assert run_outcome == "terminated", (run_outcome, rows)
    finally:
        holder.terminate()
        holder.wait()


@pytest.mark.parametrize("reserve", [False, True])
def test_a_cleanup_step_that_waits_after_a_stop_says_for_whom(bench: Bench, reserve: bool) -> None:
    """Another run waits for the instrument while this one is stopped. It gets it before the
    cleanup, which then says what it waits for; ``reserve:`` keeps it out until cleanup ended."""
    holder = _holder(bench, 1.5, after="at_a_0")
    try:
        head = "reserve: [dmm]\n" if reserve else ""
        bench.start(main=seq(step("a", "idle") + step("b"), head=head), scripted=True)
        bench.reached("a")
        if not reserve:
            bench.reached_file("held")
        bench.send(signal.SIGINT)
        assert bench.finish() == 2, bench.text()
        log, text = bench.log(), bench.text()
        assert "run off1" in log and "run off2" in log and "run b" not in log, log
        said = text.count("Cleanup step 'off1' waits for `dmm`, which pid 1 (station x, run ")
        assert said == (0 if reserve else 1), text
        assert "waits for" not in text or "add it to `reserve:`" in text, text
        holder.wait()
        before = (bench.path / "held").read_text()
        assert ("run off2" in before) is reserve, before
    finally:
        holder.terminate()
        holder.wait()


def test_the_first_ctrl_c_in_cleanup_says_what_it_did(bench: Bench) -> None:
    bench.start(main=seq(step("a"), cleanup=SLOW_OFF), scripted=True)
    bench.reached("off1")
    bench.send(signal.SIGINT)
    bench.finish()
    text = bench.text()
    assert "Stop noted: cleanup is finishing; now running step 'off1'" in text, text


def test_a_ctrl_c_the_test_swallowed_does_not_cost_the_cleanup(bench: Bench) -> None:
    (bench.path / "test_sw.py").write_text(_SWALLOW)
    bench.start(
        main=seq("  - {name: e, test: test_sw.py::eat}\n" + step("b", what="wait")), scripted=True
    )
    bench.reached("eat")
    bench.wait(0.3)  # the body is inside its try
    bench.send(signal.SIGINT)
    assert bench.finish() == 2, bench.text()
    log = bench.log()
    assert "ate" in log and "run off1" in log and "run off2" in log, log
    assert "run b" not in log, log  # a swallowed stop never starts another step
    run_outcome, _ = bench.records()[0]
    assert run_outcome == "terminated", run_outcome


@pytest.mark.parametrize(
    ("which", "named"),
    [
        ("error", ["cleanup step 'off1' errored"]),
        ("fail", ["cleanup step 'off2' failed"]),
        ("both", ["cleanup step 'off1' errored", "cleanup step 'off2' failed"]),
    ],
)
def test_a_stopped_run_stays_terminated_and_names_the_cleanup_steps_that_broke(
    bench: Bench, which: str, named: list[str]
) -> None:
    bench.start(main=seq(step("a", what="wait"), cleanup=_broken_cleanup(which)), scripted=True)
    bench.reached("a")
    bench.send(signal.SIGINT)
    assert bench.finish() == 2, bench.text()
    run_outcome, _ = bench.records()[0]
    assert run_outcome == "terminated", run_outcome
    message = bench.run_message() or ""
    assert message.startswith("stopped with Ctrl-C; "), message
    assert all(text in message for text in named), message
    text = bench.text()
    assert "cleanup did not finish cleanly" in text, text
    assert all(text_ in text for text_ in named), text


def test_a_stop_with_clean_cleanup_keeps_its_message(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="wait")), scripted=True)
    bench.reached("a")
    bench.send(signal.SIGINT)
    assert bench.finish() == 2, bench.text()
    assert bench.run_message() == "stopped with Ctrl-C"
    assert "cleanup did not finish cleanly" not in bench.text()


def test_a_stop_while_step_one_waits_disconnects_the_instruments(bench: Bench) -> None:
    holder = _holder(bench, 25)
    try:
        bench.start(main=seq(A_B, ON), scripted=True)
        bench.reached("loop")
        bench.wait(1.5)
        bench.send(signal.SIGINT)
        bench.finish()
        assert bench.log().count("dmm disconnect") == 1, bench.log()
    finally:
        holder.terminate()
        holder.wait()


def test_the_output_pipe_closing_does_not_cut_cleanup_short(bench: Bench) -> None:
    bench.start(pipe=True, main=seq(step("a", what="wait"), cleanup=SLOW_OFF), process=True)
    bench.reached("a")
    assert bench.proc is not None and bench.proc.stdout is not None
    bench.proc.stdout.close()  # `| tee` went away with the Ctrl-C
    bench.send(signal.SIGINT)
    bench.reached("off1")
    bench.finish()
    log = bench.log()
    assert "end off1" in log and "run off2" in log, log
    assert bench.records()[0][0] == "terminated"


def test_a_stop_after_a_broken_cleanup_step_keeps_the_stop_first(bench: Bench) -> None:
    cleanup = step("off1", "off", what="error") + step("off2", params="{what: wait, seconds: 2}")
    bench.start(main=seq(step("a"), cleanup=cleanup), scripted=True)
    bench.reached("off2")
    bench.send(signal.SIGINT)
    bench.finish()
    assert bench.run_message() == "stopped with Ctrl-C; cleanup step 'off1' errored"
    assert bench.records()[0][0] == "terminated"


@SECTIONS
def test_ctrl_backslash_ends_the_run_without_the_rest_of_cleanup(
    bench: Bench, section: str
) -> None:
    main, waiting = _waiting_in(section)
    bench.start(main=main, process=True)
    bench.reached(waiting)
    bench.send(signal.SIGQUIT)
    assert bench.finish() == 2, bench.text()
    run_outcome, rows = bench.records()[0]
    log = bench.log()
    assert run_outcome == "aborted", (run_outcome, rows)
    assert "run off2" not in log and "end off1" not in log, log
    assert log.count("dmm disconnect") == 1, log
    assert dict(rows).get("off2") is None, rows
    assert "INTERNALERROR" not in bench.text()


@SECTIONS
def test_ctrl_c_pressed_many_times_skips_no_cleanup(bench: Bench, section: str) -> None:
    main, waiting = _waiting_in(section)
    if section == "cleanup":
        main = seq(step("a"), cleanup=SLOW_OFF)
        waiting = "off1"
    else:  # cleanup that lasts, so the later presses reach a running process
        main, waiting = _waiting_in(section, SLOW_OFF)
    bench.start(main=main, scripted=True)
    bench.reached(waiting)
    for _ in range(4):
        bench.send(signal.SIGINT)
        bench.wait(0.15)
    assert bench.finish() == 2, bench.text()
    run_outcome, rows = bench.records()[0]
    log = bench.log()
    assert run_outcome == "terminated", (run_outcome, rows)
    assert "run off1" in log and "run off2" in log, log
    assert log.count("bench up") == log.count("bench down"), log


def test_ctrl_c_pressed_in_bursts_between_steps_skips_no_cleanup(bench: Bench) -> None:
    quick = "".join(step(f"s{i}", "quiet") for i in range(8))
    bench.start(main=seq(step("a", what="wait") + quick, cleanup=SLOW_OFF), scripted=True)
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.reached("off1")
    for _ in range(10):
        bench.send(signal.SIGINT)
        bench.wait(0.02)
    assert bench.finish() == 2, bench.text()
    log = bench.log()
    assert "end off1" in log and "run off2" in log, log
    assert not [line for line in log if line.startswith("run s")], log


def test_two_sites_ctrl_c_many_times_clean_up_both(bench: Bench) -> None:
    # Each site's first step runs out of its own time, in the same run.
    slow = step("t", what="wait", timeout_seconds=1, on_error="continue")
    bench.start(
        sites=2,
        new_group=True,
        main=seq(slow + step("a", what="wait") + step("b"), cleanup=SLOW_OFF),
        process=True,
    )
    bench.reached("a", 0)
    bench.reached("a", 1)
    for _ in range(4):
        bench.send(signal.SIGINT, group=True)
        time.sleep(0.2)
    assert bench.finish() == 2, bench.text()
    # The orchestrator alone says it, once for the run.
    assert bench.text().count("can skip a `finally`") == (1 if skipped_finally_warning() else 0)
    records = bench.records(2)
    for site in (0, 1):
        outcome, rows = records[site]
        log = bench.log(site)
        assert outcome == "terminated", (site, outcome, log)
        assert ("t", "errored") in rows, (site, rows)
        assert "run off1" in log and "run off2" in log, (site, " | ".join(log), rows)


def test_two_sites_ctrl_backslash_ends_both_without_cleanup(bench: Bench) -> None:
    bench.start(
        sites=2,
        new_group=True,
        main=seq(step("a", what="wait") + step("b"), cleanup=SLOW_OFF),
        process=True,
    )
    bench.reached("a", 0)
    bench.reached("a", 1)
    bench.send(signal.SIGQUIT, group=True)
    assert bench.finish() == 2, bench.text()
    records = bench.records(2)
    for site in (0, 1):
        outcome, _ = records[site]
        log = bench.log(site)
        assert outcome == "aborted", (site, outcome, log)
        assert "run off2" not in log, (site, " | ".join(log))


def test_ctrl_backslash_while_a_cleanup_step_waits_for_its_instrument(bench: Bench) -> None:
    holder = _holder(bench, 30, after="at_a_0")
    try:
        bench.start(main=seq(step("a", "idle") + step("b")), process=True)
        bench.reached("a")
        deadline = time.monotonic() + 30
        while not (bench.path / "held").exists():
            assert time.monotonic() < deadline, bench.text()
            time.sleep(0.02)
        time.sleep(2.5)  # step a is over; step b waits for the instrument the holder has
        bench.send(signal.SIGINT)
        # Cleanup waits for it too, and says so while it waits, not once the step has ended.
        while "Cleanup step 'off1' waits for `dmm`" not in bench.text():
            assert time.monotonic() < deadline, bench.text()
            time.sleep(0.02)
        bench.send(signal.SIGQUIT)
        assert bench.finish() == 2, bench.text()
        run_outcome, _ = bench.records()[0]
        assert run_outcome == "aborted"
        assert "run off1" not in bench.log() and bench.log().count("dmm disconnect") == 1
    finally:
        holder.terminate()
        holder.wait()


@SECTIONS
def test_several_presses_interrupt_once_and_the_finally_finishes(
    bench: Bench, section: str
) -> None:
    main, waiting = _slow_finally(section)
    bench.start(main=main, scripted=True)
    bench.reached(waiting)
    for _ in range(4):
        bench.send(signal.SIGINT)
        bench.wait(0.2)
    assert bench.finish() == 2, bench.text()
    run_outcome, _ = bench.records()[0]
    log = bench.log()
    assert run_outcome == "terminated", (run_outcome, log)
    assert "finally end fin" in log, log  # the interrupted test's own finally finished
    assert "run b" not in log and "run a" not in log or section == "cleanup", log
    assert "run off1" in log and "run off2" in log, log
    assert log.count("bench up") == log.count("bench down"), log


@SECTIONS
def test_two_sites_several_presses_interrupt_once_and_the_finally_finishes(
    bench: Bench, section: str
) -> None:
    main, waiting = _slow_finally(section)
    bench.start(sites=2, new_group=True, main=main, process=True)
    bench.reached(waiting, 0)
    bench.reached(waiting, 1)
    for _ in range(4):
        bench.send(signal.SIGINT, group=True)
        time.sleep(0.2)
    assert bench.finish() == 2, bench.text()
    records = bench.records(2)
    for site in (0, 1):
        outcome, _ = records[site]
        log = bench.log(site)
        assert outcome == "terminated", (site, outcome, log)
        assert "finally end fin" in log, (site, log)
        assert "run off1" in log and "run off2" in log, (site, " | ".join(log))


_HALF_STARTED = """
from pathlib import Path
import pytest

def log(line):
    with open("psu.txt", "a") as handle:
        handle.write(line + "\\n")

@pytest.fixture(scope="session")
def psu(request):
    def left_over():
        log("left over")
        if Path("breaks").exists():
            Path("breaks").unlink()
            raise OSError("no answer")

    request.addfinalizer(left_over)
    if not Path("tried").exists():
        Path("tried").touch()
        raise KeyboardInterrupt
    log("up")
    yield "psu"
    log("down")
"""


@pytest.mark.parametrize("breaks", [False, True], ids=["clean", "its_cleanup_raises"])
def test_a_fixture_interrupted_while_it_starts_starts_again_for_cleanup(
    pytester: pytest.Pytester, breaks: bool
) -> None:
    """What the interrupted start had registered runs once, before the new start."""
    write_project(
        pytester,
        "steps:\n  - {name: a, test: 'tests/test_rail.py::test_use'}\n"
        "cleanup:\n  - {name: power_off, action: 'tests/test_rail.py::power_off'}\n",
        test_src="def test_use(psu):\n    pass\n\ndef power_off(psu):\n"
        "    open('psu.txt', 'a').write('off ' + psu + '\\n')\n",
    )
    (pytester.path / "conftest.py").write_text(_HALF_STARTED)
    if breaks:
        (pytester.path / "breaks").touch()
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret == pytest.ExitCode.INTERRUPTED
    log = (pytester.path / "psu.txt").read_text().splitlines()
    # The second "left over" is the new start's own, at the end of the session.
    assert log == ["left over", "up", "off psu", "down", "left over"]
    said = "fixture 'psu': cleanup after its interrupted start raised OSError: no answer"
    assert (said in result.stdout.str()) is breaks
