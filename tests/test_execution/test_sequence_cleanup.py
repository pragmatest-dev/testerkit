"""``setup:`` and ``cleanup:``: one real pytest process per way a run can stop.

Each test checks the recorded steps and outcomes, the run's outcome, the exit code, and the log
the steps and fixtures write themselves (what really ran, in order).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.data_dir import resolve_data_dir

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
from pathlib import Path
import pytest
from testerkit.prompts import PromptCancelledError, set_prompt_handler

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
    raise PromptCancelledError("the operator pressed Stop")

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
    if what == "flaky" and not Path("flaky").exists():
        Path("flaky").touch()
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

def quiet(request, bench):
    log("run " + request.node.originalname)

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
    def __init__(self, path: Path) -> None:
        self.path = path
        self.session = str(uuid4())
        self.serial = f"SN-{self.session[:8]}"
        self.proc: subprocess.Popen[bytes] | None = None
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
        **files: str,
    ) -> None:
        for name, text in files.items():
            (self.path / "sequences" / f"{name}.yaml").write_text(textwrap.dedent(text))
        if sites > 1:
            with open(self.path / "fixture.yaml", "a") as handle:
                handle.write("sites: [{name: left}, {name: right}]\n")
        serials = ",".join(f"{self.serial}-{i}" for i in range(sites))
        env = {**os.environ, "_TESTERKIT_SESSION_ID": self.session, **(env or {})}
        env["PYTHONPATH"] = os.pathsep.join([str(self.path), env.get("PYTHONPATH", "")])
        env.pop("TESTERKIT_AUTO_CONFIRM", None)
        env.pop("PYTEST_XDIST_WORKER", None)
        self.out = open(self.path / "out.txt", "w+")  # noqa: SIM115
        self.proc = subprocess.Popen(
            [
                sys.executable, "-m", "pytest", "--sequence=main", *args,
                f"--fixture={self.path / 'fixture.yaml'}",
                f"--station={self.path / 'station.yaml'}",
                f"{'--uut-serials' if sites > 1 else '--uut-serial'}={serials}",
                f"--data-dir={resolve_data_dir()}",
                "-p", "no:cacheprovider", "-p", "no:randomly",
            ],
            stdout=self.out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            cwd=self.path, env=env, start_new_session=new_group,
        )  # fmt: skip

    def reached(self, name: str, site: int = 0) -> None:
        assert self.proc is not None
        deadline = time.monotonic() + 60
        while not (self.path / f"at_{name}_{site}").exists():
            about = f"code={self.proc.poll()} logs={[self.log(0), self.log(1)]}\n{self.text()}"
            assert self.proc.poll() is None, about
            assert time.monotonic() < deadline, about
            time.sleep(0.02)

    def send(self, signum: int, *, group: bool = False) -> None:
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
        assert self.proc is not None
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
def bench(tmp_path: Path) -> Any:
    made = Bench(tmp_path)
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
    # An error stops the run (`on_error` defaults to `stop`): the steps are not started.
    bench.check(1, "errored", pwr="errored", a=None, b=None, off1="passed", off2="passed")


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


@SIGNALS
def test_signal_in_body(bench: Bench, signum: int) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b")))
    bench.reached("a")
    bench.send(signum)
    log = bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")
    assert "end a" not in log


@SIGNALS
def test_signal_in_fixture_setup(bench: Bench, signum: int) -> None:
    bench.start(main=seq(step("a", "act_slow_up") + step("b")))
    bench.reached("setup")
    bench.send(signum)
    log = bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")
    assert log.index("outer down") < log.index("run off1")


@SIGNALS
def test_signal_in_teardown(bench: Bench, signum: int) -> None:
    bench.start(main=seq(step("a", "act_slow_down") + step("b")))
    bench.reached("teardown")
    bench.send(signum)
    log = bench.check(2, "terminated", a="done", b=None, off1="passed", off2="passed")
    assert log.index("slow_down done") < log.index("outer down") < log.index("run off1")


def test_signal_in_setup_step(bench: Bench) -> None:
    bench.start(main=seq(A_B, step("pwr", what="wait")))
    bench.reached("pwr")
    bench.send(signal.SIGINT)
    bench.check(2, "terminated", pwr="terminated", a=None, b=None, off1="passed", off2="passed")


SLOW_OFF = step("off1", params="{what: wait, seconds: 2}") + step("off2", "off")


def test_second_sigint_in_cleanup_skips_the_rest(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=SLOW_OFF))
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.reached("off1")
    bench.send(signal.SIGINT)
    log = bench.check(2, "aborted", a="terminated", b=None, off1="terminated", off2=None)
    assert "end off1" not in log


def test_first_sigint_in_cleanup_skips_nothing(bench: Bench) -> None:
    bench.start(main=seq(A_B, cleanup=SLOW_OFF))
    bench.reached("off1")
    bench.send(signal.SIGINT)
    log = bench.check(2, "terminated", a="passed", b="passed", off1="passed", off2="passed")
    assert "end off1" in log


def test_sigint_then_sigterm_is_one_stop(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=SLOW_OFF))
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.reached("off1")
    bench.send(signal.SIGTERM)
    bench.check(2, "terminated", a="terminated", b=None, off1="passed", off2="passed")


def test_sigint_in_the_last_teardown(bench: Bench) -> None:
    bench.start(main=seq(step("a"), cleanup=step("off1", "act_slow_down")))
    bench.reached("teardown")
    bench.send(signal.SIGINT)
    bench.check(2, "terminated", a="passed", off1="done")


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


@pytest.mark.parametrize("how", ["sigint", "-x"])
def test_caller_stopped_inside_a_call(bench: Bench, how: str) -> None:
    what = "wait" if how == "sigint" else "fail"
    child = seq(step("c1", what=what) + step("c2"), "", CHILD_OFF)
    flags = ["-x"] if how == "-x" else []
    bench.start(*flags, main=seq(call("kid", "child") + step("b")), child=child)
    if how == "sigint":
        bench.reached("c1")
        bench.send(signal.SIGINT)
    ended = "terminated" if how == "sigint" else "failed"
    bench.check(
        2 if how == "sigint" else 1, ended, kid=ended, kid__c1=ended, kid__c2=None,
        kid__coff="passed", b=None, off1="passed", off2="passed",
    )  # fmt: skip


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


def test_signal_in_a_reruns_setup(bench: Bench) -> None:
    bench.start(main=seq(step("a", "act_slow_retry", retry="{max_retries: 1}") + step("b")))
    bench.reached("setup")
    bench.send(signal.SIGINT)
    assert bench.finish() == 2, bench.text()
    outcome, rows = bench.records()[0]
    assert outcome == "terminated", (rows, bench.text())
    log = bench.log()
    assert log[-5:] == ["run off1", "run off2", "bench down", "dmm disconnect"][-5:] or (
        log.index("run off2") < log.index("bench down") < len(log)
    ), log
    assert log.count("bench down") == log.count("bench up") == 1, log
    assert log.count("module down") == log.count("module up"), log


def test_pytest_exit_in_body(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="exit") + step("b")))
    bench.finish()
    _, rows = bench.records()[0]
    assert dict(rows)["off2"] == "passed", (rows, bench.text())
    assert bench.proc is not None and bench.proc.returncode == 7


def test_no_cleanup_list_is_unchanged(bench: Bench) -> None:
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=""))
    bench.reached("a")
    bench.send(signal.SIGINT)
    bench.check(2, "terminated", a="terminated", b=None)


@pytest.mark.parametrize("trial", range(12))
def test_sigint_at_any_moment(bench: Bench, trial: int) -> None:
    """One Ctrl-C at 12 moments spread over the run: cleanup runs whenever a step had started."""
    steps = "".join(step(name, "act_brief") for name in "abcde")
    bench.start(main=seq(steps, step("pwr", "act_brief")))
    deadline = time.monotonic() + 60
    while not bench.log():
        assert time.monotonic() < deadline, bench.text()
        time.sleep(0.002)
    time.sleep(trial * 0.02)
    assert bench.proc is not None
    if bench.proc.poll() is None:
        bench.send(signal.SIGINT)
    code = bench.finish()
    log = bench.log()
    about = f"{code} log={log}\n{bench.text()}"
    assert "INTERNALERROR" not in bench.text(), about
    if not any(line.startswith("run") for line in log):
        return  # stopped before step 1 began: nothing was set up, so nothing is cleaned up
    assert log.count("dmm disconnect") == 1 and log.count("bench up") == log.count("bench down")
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


@pytest.mark.parametrize("trial", range(8))
def test_second_sigint_at_any_moment(bench: Bench, trial: int) -> None:
    """The second Ctrl-C at 8 moments after the first: the run is still ended and recorded."""
    cleanup = "".join(step(name, "act_brief") for name in ("off1", "off2", "off3"))
    bench.start(main=seq(step("a", what="wait") + step("b"), cleanup=cleanup))
    bench.reached("a")
    bench.send(signal.SIGINT)
    time.sleep(0.005 + trial * 0.02)
    assert bench.proc is not None
    if bench.proc.poll() is None:
        bench.send(signal.SIGINT)
    code = bench.finish()
    outcome, rows = bench.records()[0]
    log = bench.log()
    about = f"{code} {outcome} {rows}\nlog={log}\n{bench.text()}"
    # A second stop skips the cleanup that is left: ABORTED. One that came as the cleanup ended
    # skipped nothing.
    left = dict(rows).get("off3") != "passed"
    assert outcome == ("aborted" if left else "terminated"), about
    assert code in (2, -signal.SIGINT), about
    assert log.count("bench down") == 1 and log.count("dmm disconnect") == 1, about
    assert "INTERNALERROR" not in bench.text(), about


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


def test_a_stop_before_the_first_step_starts_runs_no_cleanup(bench: Bench) -> None:
    bench.start(env={"SLOW_CONNECT": "1"}, main=seq(A_B, ON))
    bench.reached("connect")
    bench.send(signal.SIGINT)
    assert bench.finish() == 2, bench.text()
    log = bench.log()
    assert not [line for line in log if line.startswith("run")], log
    assert "INTERNALERROR" not in bench.text()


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
