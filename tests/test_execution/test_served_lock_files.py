"""A shared instrument or switch the instrument server serves excludes, and is excluded by, a
separate run on the same PC that reaches it through lock files.

Real processes: a two-site launch (an orchestrator and two sites) and a separate pytest run,
both on one resource name, with start and end times logged by the tests. Each test uses a
resource name of its own, so the machine's lock files of other tests never interfere. Run them
one at a time: every test starts several pytest processes.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import uuid
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import yaml

from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    acquire_resource,
    release_resource,
)
from tests.polling import wait_until

_DRIVERS = """
class FakePsu:
    def __init__(self, resource=""):
        self.resource = resource

    def connect(self):
        pass

    def disconnect(self):
        pass

    def read(self):
        return 1.0

    def slow(self, seconds):
        import time

        time.sleep(seconds)
        return "slow-done"


class FakePsuWithReset(FakePsu):
    def reset_mock_state(self):
        pass


class FakeMux:
    manufacturer = "Acme"
    model = "X1"
    serial = "SN-3"

    def __init__(self, resource=""):
        pass

    def connect(self):
        pass

    def close_channels(self, channels):
        pass

    def open_channels(self, channels):
        pass

    def open_all(self):
        pass

    def disconnect(self):
        pass
"""

_COMMON = """
import os
import time

LOG = os.environ["HOLD_LOG"]
SITE = os.environ.get("_TESTERKIT_SITE_INDEX", "-")
WHO = os.environ["WHO"] + ("" if SITE == "-" else f":{SITE}")
HOLD = float(os.environ.get(f"HOLD_{SITE}", os.environ.get("HOLD", "2")))


def hold(tag=""):
    with open(LOG, "a") as f:
        f.write(f"{time.time():.3f} {WHO}{tag} start {os.getpid()}\\n")
    time.sleep(HOLD)
    with open(LOG, "a") as f:
        f.write(f"{time.time():.3f} {WHO}{tag} end {os.getpid()}\\n")
"""

_PSU_TEST = (
    _COMMON
    + """
def test_hold(psu):
    psu.read()
    hold()


def test_free():
    with open(LOG, "a") as f:
        f.write(f"{time.time():.3f} {WHO} free {os.getpid()}\\n")
"""
)

_BOTH_TEST = (
    _COMMON
    + """
import pytest


@pytest.mark.skipif(SITE != "0", reason="only the left site has psu_x")
def test_both(psu, psu_x):
    psu.read()
    psu_x.read()
    hold("+both")


def test_one(psu):
    psu.read()
    hold()
"""
)

_STOP_TEST = (
    _COMMON
    + """
import pytest


@pytest.fixture
def after(psu):
    yield
    try:
        value = psu.read()
        note = f"teardown read {value}"
    except BaseException as exc:
        note = f"teardown failed {type(exc).__name__}"
    with open(LOG, "a") as f:
        f.write(f"{time.time():.3f} {WHO} {note.replace(' ', '_')} {os.getpid()}\\n")


def test_stopped(psu, after):
    with open(LOG, "a") as f:
        f.write(f"{time.time():.3f} {WHO} start {os.getpid()}\\n")
    psu.slow(4)
"""
)

_WHOLE_TEST = (
    _COMMON
    + """
def test_hold(mux):
    hold()
"""
)

_ROUTE_TEST = (
    _COMMON
    + """
import pytest


@pytest.mark.testerkit_connections(["vout"])
def test_hold(context, routes):
    for _ in context.connections:
        with routes.for_pin("TP1"):
            hold()
"""
)


class _Project:
    """A project folder: a station with one psu (and a switch), fixtures, the test files."""

    def __init__(self, path: Path, resource: str, psu_driver: str = "fakedrv.FakePsu") -> None:
        self.path = path
        self.resource = resource
        self.log = path / "hold.log"
        self.processes: list[subprocess.Popen[str]] = []
        (path / "fakedrv.py").write_text(textwrap.dedent(_DRIVERS))
        (path / "test_psu.py").write_text(textwrap.dedent(_PSU_TEST))
        (path / "test_stop.py").write_text(textwrap.dedent(_STOP_TEST))
        (path / "test_both.py").write_text(textwrap.dedent(_BOTH_TEST))
        (path / "test_whole.py").write_text(textwrap.dedent(_WHOLE_TEST))
        (path / "test_route.py").write_text(textwrap.dedent(_ROUTE_TEST))
        instruments = {
            "psu": {"type": "psu", "driver": psu_driver, "resource_name": resource},
            "psu_x": {"type": "psu", "driver": psu_driver, "resource_name": resource},
            "psu_b": {"type": "psu", "driver": "fakedrv.FakePsu", "resource_name": resource},
            "mux": {"type": "switch", "driver": "fakedrv.FakeMux", "resource_name": resource},
            "dmm": {"type": "dmm", "mock": True},
        }
        (path / "station.yaml").write_text(
            yaml.safe_dump({"name": "Shared", "instruments": instruments})
        )
        self.fixture("psu_two", {"connections": _psu_connection("psu"), "sites": _sites()})
        self.fixture(
            "psu_extra",
            {
                "connections": _psu_connection("psu"),
                "sites": [
                    {
                        "name": "left",
                        "connections": {
                            "vx": {**_psu_connection("psu_x")["vout"], "uut_pin": "TP2"}
                        },
                    },
                    {"name": "right"},
                ],
            },
        )
        self.fixture("psu_one", {"connections": _psu_connection("psu")})
        self.fixture(
            "psu_names",
            {
                "connections": _psu_connection("psu"),
                "sites": [
                    {"name": "left"},
                    {"name": "right", "connections": {"vout": {"instrument_role": "psu_b"}}},
                ],
            },
        )
        self.fixture(
            "whole_two",
            {
                "connections": {"c": {"instrument_role": "mux", "instrument_channel": "1"}},
                "sites": _sites(),
            },
        )
        self.fixture(
            "whole_one",
            {"connections": {"c": {"instrument_role": "mux", "instrument_channel": "1"}}},
        )
        self.fixture(
            "route_two",
            {
                "connections": _route_connection("101"),
                "sites": [
                    {"name": "left"},
                    {"name": "right", "connections": {"vout": {"route": _route("102")}}},
                ],
            },
        )
        for channel in ("102", "103"):
            self.fixture(f"route_{channel}", {"connections": _route_connection(channel)})

    def fixture(self, name: str, content: dict) -> None:
        (self.path / f"{name}.yaml").write_text(yaml.safe_dump(content))

    def start(
        self, test: str, fixture: str, who: str, *, hold: float, serials: str = "", **env: str
    ) -> subprocess.Popen[str]:
        """Start a pytest run (a launch when *serials* names two) without waiting for it."""
        args = [
            sys.executable,
            "-m",
            "pytest",
            str(self.path / test),
            f"--fixture={self.path / (fixture + '.yaml')}",
            f"--station={self.path / 'station.yaml'}",
            f"--uut-serials={serials or uuid4().hex}",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
        ]
        process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            env={
                **os.environ,
                "HOLD_LOG": str(self.log),
                "WHO": who,
                "HOLD": str(hold),
                "PYTHONPATH": os.pathsep.join([str(self.path), os.environ.get("PYTHONPATH", "")]),
                **env,
            },
        )
        self.processes.append(process)
        return process

    def launch(self, test: str, fixture: str, *, hold: float, **env: str) -> subprocess.Popen[str]:
        return self.start(
            test, fixture, "launch", hold=hold, serials=f"{uuid4().hex},{uuid4().hex}", **env
        )

    def lines(self) -> list[list[str]]:
        return (
            [line.split() for line in self.log.read_text().splitlines()]
            if self.log.exists()
            else []
        )

    def started(self, who: str) -> bool:
        return any(line[1].startswith(who) and line[2] == "start" for line in self.lines())

    def spans(self) -> dict[str, tuple[float, float]]:
        """Start and end of each hold, by who."""
        begun: dict[str, float] = {}
        spans: dict[str, tuple[float, float]] = {}
        for stamp, who, event, _ in self.lines():
            if event == "start":
                begun[who] = float(stamp)
            else:
                spans[who] = (begun[who], float(stamp))
        return spans

    def finish(self, process: subprocess.Popen[str], timeout: float = 240) -> str:
        output, _ = process.communicate(timeout=timeout)
        process.stdout.close()  # type: ignore[union-attr]
        assert process.returncode == 0, output
        return output

    def kill_all(self) -> None:
        for process in self.processes:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            if process.stdout is not None:
                process.stdout.close()


def _sites() -> list[dict]:
    return [{"name": "left"}, {"name": "right"}]


def _psu_connection(role: str) -> dict:
    return {"vout": {"instrument_role": role, "instrument_channel": "1", "uut_pin": "TP1"}}


def _route(channel: str) -> dict:
    return {"switch_role": "mux", "channels": [channel]}


def _route_connection(channel: str) -> dict:
    return {
        "vout": {
            "instrument_role": "dmm",
            "instrument_channel": "1",
            "uut_pin": "TP1",
            "route": _route(channel),
        }
    }


@pytest.fixture
def project(request: pytest.FixtureRequest, tmp_path: Path):
    resource = f"FAKE::{uuid.uuid4().hex}::INSTR"
    found = _Project(tmp_path, resource, getattr(request, "param", "fakedrv.FakePsu"))
    yield found
    found.kill_all()


def _no_overlap(spans: dict[str, tuple[float, float]]) -> None:
    ordered = sorted(spans.items(), key=lambda item: item[1][0])
    for (first, (_, first_end)), (second, (second_start, _)) in zip(
        ordered, ordered[1:], strict=False
    ):
        assert second_start >= first_end - 0.05, f"{first} and {second} overlapped: {spans}"


def _meta() -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=uuid4(),
        station_definition="probe",
        role="psu",
        acquired_at=datetime.now(UTC),
    )


def _wait_free(resource: str, timeout: float = 30.0) -> None:
    """Wait until a separate process (this one) can take *resource*'s lock file."""

    def _try() -> bool | None:
        try:
            lock = acquire_resource(resource, _meta(), timeout=0)
        except ResourceInUse:
            return None
        release_resource(resource, lock)
        return True

    wait_until(_try, timeout=timeout, interval=0.1, what=f"{resource} to be free")


class TestSharedInstrument:
    def test_a_launch_then_a_separate_run_never_overlap(self, project: _Project) -> None:
        launch = project.launch("test_psu.py", "psu_two", hold=3)
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        separate = project.start("test_psu.py", "psu_one", "sep", hold=1)
        project.finish(launch)
        project.finish(separate)
        spans = project.spans()
        assert len(spans) == 3
        _no_overlap(spans)

    def test_a_separate_run_then_a_launch_never_overlap(self, project: _Project) -> None:
        separate = project.start("test_psu.py", "psu_one", "sep", hold=4)
        wait_until(lambda: project.started("sep"), timeout=120, what="the separate run to hold")
        launch = project.launch("test_psu.py", "psu_two", hold=1)
        project.finish(separate)
        project.finish(launch)
        spans = project.spans()
        assert len(spans) == 3
        _no_overlap(spans)

    def test_a_separate_run_with_no_wait_fails_naming_the_site_that_holds_it(
        self, project: _Project
    ) -> None:
        launch = project.launch("test_psu.py", "psu_two", hold=60, HOLD_1="60")
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        site = {"launch:0": "left", "launch:1": "right"}[project.lines()[0][1]]
        with pytest.raises(ResourceInUse) as error:
            acquire_resource(project.resource, _meta(), timeout=0)
        assert f"site='{site}'" in str(error.value)
        assert "role='psu'" in str(error.value)
        assert error.value.holder is not None and error.value.holder.site == site
        os.killpg(launch.pid, signal.SIGKILL)

    def test_a_killed_site_frees_the_lock_file(self, project: _Project) -> None:
        launch = project.launch("test_psu.py", "psu_two", hold=60)
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        with pytest.raises(ResourceInUse):
            acquire_resource(project.resource, _meta(), timeout=0)
        first, _, _, pid = project.lines()[0]
        os.kill(int(pid), signal.SIGKILL)
        # The lock file passes to the other site: its note now names that site.
        other, site = ("launch:1", "right") if first == "launch:0" else ("launch:0", "left")
        wait_until(lambda: project.started(other), timeout=150, what="the other site to hold")
        with pytest.raises(ResourceInUse) as error:
            acquire_resource(project.resource, _meta(), timeout=0)
        assert f"site='{site}'" in str(error.value)
        os.killpg(launch.pid, signal.SIGKILL)

    def test_a_killed_orchestrator_frees_the_lock_file(self, project: _Project) -> None:
        launch = project.launch("test_psu.py", "psu_two", hold=60, HOLD_1="60")
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        with pytest.raises(ResourceInUse):
            acquire_resource(project.resource, _meta(), timeout=0)
        os.kill(launch.pid, signal.SIGKILL)
        _wait_free(project.resource)
        os.killpg(launch.pid, signal.SIGKILL)

    def test_a_stopped_run_frees_the_lock_file(self, project: _Project) -> None:
        launch = project.launch("test_psu.py", "psu_two", hold=60, HOLD_1="60")
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        with pytest.raises(ResourceInUse):
            acquire_resource(project.resource, _meta(), timeout=0)
        os.kill(launch.pid, signal.SIGINT)
        _wait_free(project.resource, timeout=60)
        os.killpg(launch.pid, signal.SIGKILL)

    def test_sites_that_name_one_resource_differently_take_turns(self, project: _Project) -> None:
        launch = project.launch("test_psu.py", "psu_names", hold=2)
        project.finish(launch)
        spans = project.spans()
        assert len(spans) == 2
        _no_overlap(spans)


_DRIVER_CASES = pytest.mark.parametrize(
    "project",
    ["fakedrv.FakePsu", "fakedrv.FakePsuWithReset"],
    ids=["no_reset_mock_state", "with_reset_mock_state"],
    indirect=True,
)


class TestSetupTouchesOnlyWhatTheTestReserved:
    @_DRIVER_CASES
    def test_a_test_with_no_shared_instrument_runs_while_another_site_holds_one(
        self, project: _Project
    ) -> None:
        launch = project.launch("test_psu.py", "psu_two", hold=3)
        output = project.finish(launch)
        assert "error" not in output.lower().replace("0 errors", ""), output
        assert len([line for line in project.lines() if line[2] == "free"]) == 2


class TestStoppedSiteStillUsesTheInstrument:
    def test_a_site_stopped_in_a_shared_call_reads_its_instrument_in_teardown(
        self, project: _Project
    ) -> None:
        launch = project.launch("test_stop.py", "psu_two", hold=0)
        wait_until(lambda: project.started("launch"), timeout=120, what="a site to be in its call")
        first, _, _, pid = project.lines()[0]
        os.kill(int(pid), signal.SIGINT)  # the operator's Stop reaches the site mid-call
        notes = wait_until(
            lambda: [line for line in project.lines() if line[2].startswith("teardown")] or None,
            timeout=90,
            what="the stopped site's teardown",
        )
        assert notes[0][2] == "teardown_read_1.0", notes
        os.killpg(launch.pid, signal.SIGKILL)


class TestOneResourceUnderTwoRoles:
    def test_a_site_holding_one_role_and_asking_for_the_other_does_not_wait_for_itself(
        self, project: _Project
    ) -> None:
        launch = project.launch("test_both.py", "psu_extra", hold=2)
        output = project.finish(launch, timeout=120)
        spans = project.spans()
        assert len(spans) == 3, output
        _no_overlap(spans)


class TestSharedSwitch:
    def test_whole_switch_launch_then_separate_never_overlap(self, project: _Project) -> None:
        launch = project.launch("test_whole.py", "whole_two", hold=3)
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        separate = project.start("test_whole.py", "whole_one", "sep", hold=1)
        project.finish(launch)
        project.finish(separate)
        spans = project.spans()
        assert len(spans) == 3
        _no_overlap(spans)

    def test_whole_switch_separate_then_launch_never_overlap(self, project: _Project) -> None:
        separate = project.start("test_whole.py", "whole_one", "sep", hold=4)
        wait_until(lambda: project.started("sep"), timeout=120, what="the separate run to hold")
        launch = project.launch("test_whole.py", "whole_two", hold=1)
        project.finish(separate)
        project.finish(launch)
        spans = project.spans()
        assert len(spans) == 3
        _no_overlap(spans)

    def test_overlapping_channels_launch_then_separate_never_overlap(
        self, project: _Project
    ) -> None:
        launch = project.launch("test_route.py", "route_two", hold=4)
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        separate = project.start("test_route.py", "route_102", "sep", hold=1)
        project.finish(launch)
        project.finish(separate)
        spans = project.spans()
        assert len(spans) == 3
        _no_overlap({"launch:1": spans["launch:1"], "sep": spans["sep"]})

    def test_overlapping_channels_separate_then_launch_never_overlap(
        self, project: _Project
    ) -> None:
        separate = project.start("test_route.py", "route_102", "sep", hold=5)
        wait_until(lambda: project.started("sep"), timeout=120, what="the separate run to hold")
        launch = project.launch("test_route.py", "route_two", hold=1)
        project.finish(separate)
        project.finish(launch)
        spans = project.spans()
        assert len(spans) == 3
        _no_overlap({"launch:1": spans["launch:1"], "sep": spans["sep"]})

    def test_other_channels_run_at_the_same_time(self, project: _Project) -> None:
        launch = project.launch("test_route.py", "route_two", hold=12)
        wait_until(lambda: project.started("launch"), timeout=120, what="the launch to hold")
        separate = project.start("test_route.py", "route_103", "sep", hold=2)
        project.finish(launch)
        project.finish(separate)
        spans = project.spans()
        launch_end = min(end for who, (_, end) in spans.items() if who.startswith("launch"))
        assert spans["sep"][0] < launch_end, f"the separate run waited for the launch: {spans}"
        assert (
            spans["launch:0"][0] < spans["launch:1"][1]
            and spans["launch:1"][0] < spans["launch:0"][1]
        )

    def test_a_started_launch_still_serves_its_own_sites_side_by_side(
        self, project: _Project
    ) -> None:
        launch = project.launch("test_route.py", "route_two", hold=3)
        project.finish(launch)
        spans = project.spans()
        assert (
            spans["launch:0"][0] < spans["launch:1"][1]
            and spans["launch:1"][0] < spans["launch:0"][1]
        )
