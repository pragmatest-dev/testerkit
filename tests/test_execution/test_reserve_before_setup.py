"""A test reserves what it takes before it starts and gives it back after its teardown.

Real processes, both protection paths: sites of one run (the orchestrator serves the shared
instruments) and independent pytest processes on one machine (file locks). Each scenario is a
project in a temp dir with fake drivers; resource names are unique per test, and runs go to the
project data dir under unique serials (never a temp data dir).
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import IO
from uuid import uuid4

import pytest

from testerkit.data.data_dir import resolve_data_dir

_DRIVERS = """
import os
from pathlib import Path


class Instrument:
    def __init__(self, resource=""):
        self.resource = resource

    def connect(self): pass
    def disconnect(self): pass
    def reset_mock_state(self): pass
    def read(self): return 1.0


class Exclusive(Instrument):
    # An instrument one process at a time can connect to (a serial port, say).

    def connect(self):
        import fcntl

        self._port = open("port_" + self.resource.split("::")[0], "w")
        try:
            fcntl.flock(self._port, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(f"port {self.resource} is busy: {exc}") from exc

    def disconnect(self):
        self._port.close()


class Mux(Instrument):
    def _log(self, line):
        with open("mux.log", "a") as handle:
            handle.write(f"{os.getpid()} {line}\\n")

    def close_channels(self, channels): self._log(f"close {channels}")
    def open_channels(self, channels): self._log(f"open {channels}")
    def open_all(self): self._log("open_all")
"""


@dataclass
class Project:
    """A project directory: drivers, one station and fixtures written by the scenario."""

    path: Path
    tag: str

    def resource(self, name: str) -> str:
        return f"{name}-{self.tag}::1"

    def station(self, roles: dict[str, str], *, exclusive: bool = False) -> None:
        """*roles* maps a role to its resource name; roles named ``mux*`` are switches, and
        with *exclusive* the others are instruments only one process at a time can connect to."""
        lines = ["name: Reserve", "instruments:"]
        for role, resource in roles.items():
            kind = "switch" if role.startswith("mux") else "dmm"
            plain = "fakedrv.Exclusive" if exclusive else "fakedrv.Instrument"
            driver = "fakedrv.Mux" if kind == "switch" else plain
            lines.append(
                f"  {role}: {{type: {kind}, driver: {driver}, resource_name: '{resource}'}}"
            )
        (self.path / "fakedrv.py").write_text(_DRIVERS)
        (self.path / "station.yaml").write_text("\n".join(lines) + "\n")

    def write(self, name: str, text: str) -> None:
        (self.path / name).write_text(textwrap.dedent(text))

    def launch(
        self,
        test_file: str | None,
        fixture: str,
        serials: list[str],
        env: dict[str, str] | None = None,
        args: tuple[str, ...] = (),
    ) -> Run:
        """Start one pytest process (an orchestrator when the fixture has sites); *args* are
        more pytest arguments, and no *test_file* runs what they select (a sequence)."""
        out = open(self.path / f"out_{uuid4().hex[:6]}.txt", "w+")  # noqa: SIM115
        flag = "--uut-serial-numbers" if len(serials) > 1 else "--uut-serial-number"
        python_path = os.pathsep.join([str(self.path), os.environ.get("PYTHONPATH", "")])
        proc = subprocess.Popen(
            [
                sys.executable, "-m", "pytest",
                *([str(self.path / test_file)] if test_file else []), *args,
                f"--fixture-definition={self.path / fixture}",
                f"--station-definition={self.path / 'station.yaml'}",
                f"{flag}={','.join(serials)}",
                f"--data-dir={resolve_data_dir()}",
                "-p", "no:cacheprovider", "-p", "no:randomly",
            ],
            stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=self.path,
            env={**os.environ, "PYTHONPATH": python_path, **(env or {})},
        )  # fmt: skip
        return Run(proc, out)


@dataclass
class Run:
    proc: subprocess.Popen[bytes]
    out: IO[str]

    def finish(self, timeout: float = 90.0) -> tuple[int, str]:
        """The exit code and output once the run is over; a run still going at *timeout* is
        stopped and fails the test (a site is waiting for another)."""
        try:
            code = self.proc.wait(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            self.proc.terminate()  # the orchestrator stops its sites
            self.proc.wait(timeout=30)
            code, timed_out = -1, True
        with self.out:
            self.out.seek(0)
            text = self.out.read()
        if timed_out:
            pytest.fail(f"the run did not finish; a site is waiting for another:\n{text}")
        return code, text


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path, uuid4().hex[:8])


def _serials(project: Project, count: int) -> list[str]:
    return [f"SN-{project.tag}-{i}" for i in range(count)]


_TWO_ROUTED = """
connections:
  vdmm:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: TP1
    route: {switch_role: mux, channels: ["1"]}
  vpsu:
    instrument_role: psu
    instrument_channel: "1"
    uut_pin: TP2
    route: {switch_role: mux, channels: ["2"]}
"""
_SITES = "sites: [{name: left}, {name: right}]\n"

_OPPOSITE = """
import os, time

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))

def test_routes(routes):
    first, second = ("TP1", "TP2") if SIDE == "0" else ("TP2", "TP1")
    with routes.for_pin(first):
        time.sleep(1)
        with routes.for_pin(second):
            time.sleep(0.2)
"""


def _roles(project: Project) -> dict[str, str]:
    return {
        "dmm": project.resource("AAA"),
        "psu": project.resource("ZZZ"),
        "mux": project.resource("MMM"),
    }


class TestOppositeOrder:
    """Two sites whose tests use the same two routed instruments in opposite order."""

    def test_two_sites_both_finish(self, project: Project) -> None:
        project.station(_roles(project))
        project.write("fixture.yaml", _TWO_ROUTED + _SITES)
        project.write("test_body.py", _OPPOSITE)
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text
        assert "site[0]: PASS" in text and "site[1]: PASS" in text, text

    def test_two_processes_both_finish(self, project: Project) -> None:
        project.station(_roles(project))
        project.write("fixture.yaml", _TWO_ROUTED)
        project.write("test_body.py", _OPPOSITE)
        runs = [
            project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
            for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
        ]
        for run in runs:
            code, text = run.finish()
            assert code == 0, text


_LEFT_RIGHT = """
connections:
  vout:
    instrument_role: dmm_left
    instrument_channel: "1"
    uut_pin: TP1
    route: {switch_role: mux, channels: ["101"]}
"""
_RIGHT_OVERRIDE = """
sites:
  - name: left
  - name: right
    connections:
      vout:
        instrument_role: dmm_right
        route: {switch_role: mux, channels: ["102"]}
"""

# Each side closes its own route and stays in it until it has seen the other side in its own.
_SIDE_BY_SIDE = """
import os, time
from pathlib import Path

def test_beside(routes):
    me = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))
    other = "1" if me == "0" else "0"
    with routes.for_pin("TP1"):
        Path(f"in_{me}.txt").write_text("x")
        deadline = time.time() + 20
        while not Path(f"in_{other}.txt").exists():
            assert time.time() < deadline, "the other side's route never closed beside this one"
            time.sleep(0.05)
"""


class TestNonOverlappingRoutes:
    def _station(self, project: Project) -> None:
        project.station(
            {
                "dmm_left": project.resource("AAA"),
                "dmm_right": project.resource("BBB"),
                "mux": project.resource("MMM"),
            }
        )

    def test_sites_route_through_one_switch_at_the_same_time(self, project: Project) -> None:
        self._station(project)
        project.write("fixture.yaml", _LEFT_RIGHT + _RIGHT_OVERRIDE)
        project.write("test_body.py", _SIDE_BY_SIDE)
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text

    def test_processes_route_through_one_switch_at_the_same_time(self, project: Project) -> None:
        self._station(project)
        project.write("fixture_left.yaml", _LEFT_RIGHT)
        project.write(
            "fixture_right.yaml",
            _LEFT_RIGHT.replace("dmm_left", "dmm_right").replace("101", "102"),
        )
        project.write("test_body.py", _SIDE_BY_SIDE)
        runs = [
            project.launch("test_body.py", f"fixture_{side}.yaml", [serial], {"SIDE": n})
            for serial, side, n in zip(
                _serials(project, 2), ("left", "right"), ("0", "1"), strict=True
            )
        ]
        for run in runs:
            code, text = run.finish()
            assert code == 0, text


# The first side holds a route for a while; the second takes the whole switch as a role
# argument, and may only start once the route has opened.
_WHOLE_AFTER_ROUTE = """
import os, time
from pathlib import Path

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))

if SIDE == "0":
    def test_route(routes):
        with routes.for_pin("TP1"):
            Path("closed.txt").write_text("x")
            time.sleep(3)
            Path("opened_at.txt").write_text(str(time.time()))
else:
    # Collected only once the other side's route is closed, so the whole-switch take below
    # has to wait for it.
    deadline = time.time() + 60
    while not Path("closed.txt").exists() and time.time() < deadline:
        time.sleep(0.05)

    def test_whole(mux):
        Path("whole_at.txt").write_text(str(time.time()))
"""
_ONE_ROUTE = """
connections:
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: TP1
    route: {switch_role: mux, channels: ["1"]}
"""


class TestWholeSwitch:
    def _assert_after_the_route(self, project: Project) -> None:
        opened = float((project.path / "opened_at.txt").read_text())
        whole = float((project.path / "whole_at.txt").read_text())
        assert whole >= opened - 0.05, "the whole-switch test ran while the route was closed"

    def test_a_site_waits_for_another_sites_route_and_then_runs(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA"), "mux": project.resource("MMM")})
        project.write("fixture.yaml", _ONE_ROUTE + _SITES)
        project.write("test_body.py", _WHOLE_AFTER_ROUTE)
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text
        self._assert_after_the_route(project)

    def test_a_process_waits_for_another_processs_route_and_then_runs(
        self, project: Project
    ) -> None:
        project.station({"dmm": project.resource("AAA"), "mux": project.resource("MMM")})
        project.write("fixture.yaml", _ONE_ROUTE)
        project.write("test_body.py", _WHOLE_AFTER_ROUTE)
        runs = [
            project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
            for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
        ]
        for run in runs:
            code, text = run.finish()
            assert code == 0, text
        self._assert_after_the_route(project)


# The teardown uses the instrument after the test body; by then the other side is waiting for it.
_TEARDOWN_USES = """
import time
import pytest
from testerkit.execution._state import get_instrument_pool

@pytest.fixture
def cleanup(dmm):
    yield
    time.sleep(1.5)  # the other side has been waiting for the dmm all this time
    assert get_instrument_pool().holds_reservation("dmm"), "nothing was reserved in teardown"
    assert dmm.read() == 1.0

def test_x(cleanup):
    time.sleep(0.5)
"""
_ONE_DMM = """
connections:
  vout: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
"""


class TestTeardownKeepsTheReservation:
    def test_sites(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM + _SITES)
        project.write("test_body.py", _TEARDOWN_USES)
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text

    def test_processes(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM)
        project.write("test_body.py", _TEARDOWN_USES)
        runs = [
            project.launch("test_body.py", "fixture.yaml", [serial])
            for serial in _serials(project, 2)
        ]
        for run in runs:
            code, text = run.finish()
            assert code == 0, text


_TWO_ROLES_ONE_SWITCH = """
connections:
  va:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: TP1
    route: {switch_role: mux_a, channels: ["1"]}
  vb:
    instrument_role: dmm
    instrument_channel: "2"
    uut_pin: TP2
    route: {switch_role: mux_b, channels: ["2"]}
"""
_BOTH_ROLES = """
def test_both(mux_a, mux_b):
    assert mux_a is not None and mux_b is not None
"""


class TestOneSessionNamesASwitchTwice:
    def _station(self, project: Project) -> None:
        shared = project.resource("MMM")
        project.station({"dmm": project.resource("AAA"), "mux_a": shared, "mux_b": shared})

    def test_sites(self, project: Project) -> None:
        self._station(project)
        project.write("fixture.yaml", _TWO_ROLES_ONE_SWITCH + _SITES)
        project.write("test_body.py", _BOTH_ROLES)
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text

    def test_processes(self, project: Project) -> None:
        self._station(project)
        project.write("fixture.yaml", _TWO_ROLES_ONE_SWITCH)
        project.write("test_body.py", _BOTH_ROLES)
        runs = [
            project.launch("test_body.py", "fixture.yaml", [serial])
            for serial in _serials(project, 2)
        ]
        for run in runs:
            code, text = run.finish()
            assert code == 0, text
