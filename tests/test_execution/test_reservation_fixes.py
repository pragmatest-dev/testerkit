"""The reservation rule, held to its ruling: what an independent review found, one test each.

Real processes on both protection paths, as in ``test_reserve_before_setup``: the sites of one
run (the orchestrator serves the shared instruments) and independent pytest processes on one
machine (file locks).
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from tests.test_execution.test_reserve_before_setup import (
    _LEFT_RIGHT,
    _ONE_DMM,
    _ONE_ROUTE,
    _RIGHT_OVERRIDE,
    _SITES,
    _TWO_ROLES_ONE_SWITCH,
    Project,
    _serials,
)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path, uuid4().hex[:8])


# Channel 1's side closes its route only once the channel 10 side is in its own (which it
# reserved before), so a reservation of channel 10 must not stand in the way of channel 1.
_ONE_AFTER_TEN = """
import os, time
from pathlib import Path

def test_beside(routes):
    me = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))
    other = "1" if me == "0" else "0"

    def wait_for(side):
        deadline = time.time() + 20
        while not Path(f"in_{side}.txt").exists():
            assert time.time() < deadline, f"side {side} never closed its route"
            time.sleep(0.05)

    if me == "0":
        wait_for("1")
    with routes.for_pin("TP1"):
        Path(f"in_{me}.txt").write_text("x")
        wait_for(other)
"""

_LEFT_ONE = _LEFT_RIGHT.replace('"101"', '"1"')
_RIGHT_TEN = _RIGHT_OVERRIDE.replace('"102"', '"10"')


def _both_finish(runs: list) -> None:
    for run in runs:
        code, text = run.finish()
        assert code == 0, text


class TestChannelNamesAreNeverPrefixes:
    """Channel 1 is not channel 10: a route on one never waits for the other's reservation."""

    def _station(self, project: Project) -> None:
        project.station(
            {
                "dmm_left": project.resource("AAA"),
                "dmm_right": project.resource("BBB"),
                "mux": project.resource("MMM"),
            }
        )

    def test_sites(self, project: Project) -> None:
        self._station(project)
        project.write("fixture.yaml", _LEFT_ONE + _RIGHT_TEN)
        project.write("test_body.py", _ONE_AFTER_TEN)
        _both_finish([project.launch("test_body.py", "fixture.yaml", _serials(project, 2))])

    def test_processes(self, project: Project) -> None:
        self._station(project)
        project.write("fixture_left.yaml", _LEFT_ONE)
        project.write(
            "fixture_right.yaml",
            _LEFT_ONE.replace("dmm_left", "dmm_right").replace('"1"]', '"10"]'),
        )
        project.write("test_body.py", _ONE_AFTER_TEN)
        _both_finish(
            [
                project.launch("test_body.py", f"fixture_{side}.yaml", [serial], {"SIDE": n})
                for serial, side, n in zip(
                    _serials(project, 2), ("left", "right"), ("0", "1"), strict=True
                )
            ]
        )


_BUCK = """
steps:
  - name: meter_a
    test: test_body.py::test_rail
  - name: meter_b
    test: test_body.py::test_rail
    roles: {dmm: dmm_b}
"""
_REPOINT_FIXTURE = """
connections:
  a: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
  b: {instrument_role: dmm_b, instrument_channel: "1", uut_pin: TP2}
"""


class TestARepointedRoleIsJudgedByItsTarget:
    def test_sites(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA"), "dmm_b": project.resource("BBB")})
        project.write("fixture.yaml", _REPOINT_FIXTURE + _SITES)
        (project.path / "sequences").mkdir()
        project.write("sequences/buck.yaml", _BUCK)
        project.write("test_body.py", "def test_rail(dmm):\n    assert dmm.read() == 1.0\n")
        run = project.launch(None, "fixture.yaml", _serials(project, 2), args=("--sequence=buck",))
        code, text = run.finish()
        assert code == 0, text
        assert "did not take it" not in text, text


_PRIVATE = """
connections:
  vout: {instrument_role: dmm_left, instrument_channel: "1", uut_pin: TP1}
sites:
  - name: left
  - name: right
    connections:
      vout: {instrument_role: dmm_right}
"""


class TestASiteConnectsOnlyItsOwnInstruments:
    def test_sites_with_instruments_only_one_connection_can_hold(
        self,
        project: Project,
    ) -> None:
        project.station(
            {"dmm_left": project.resource("AAA"), "dmm_right": project.resource("BBB")},
            exclusive=True,
        )
        project.write("fixture.yaml", _PRIVATE)
        project.write(
            "test_body.py",
            "import time\n"
            "def test_x(pins):\n    assert pins['TP1'].instrument.read() == 1.0\n"
            "    time.sleep(2)\n",
        )
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text


_LATE = """
import pytest


@pytest.fixture
def rig(dmm):
    return dmm


@pytest.fixture
def dynamic(request):
    return request.getfixturevalue("dmm")


def test_from_a_fixture(dynamic):
    print("REACHED from a fixture")


def test_through_a_helper_fixture(request):
    request.getfixturevalue("rig")
    print("REACHED through a helper")


def test_pins_late(request):
    request.getfixturevalue("pins")
    print("REACHED pins")


def test_routes_late(request):
    request.getfixturevalue("routes")
    print("REACHED routes")


def test_fixture_manager_late(request):
    request.getfixturevalue("fixture_manager")
    print("REACHED fixture_manager")


def test_dmm_late(request):
    request.getfixturevalue("dmm")
    print("REACHED dmm")
"""


class TestSharedInstrumentsCannotBeReachedUnreserved:
    def test_every_late_request_fails_at_once_with_the_advice(
        self,
        project: Project,
    ) -> None:
        project.station({"dmm": project.resource("AAA"), "mux": project.resource("MMM")})
        project.write("fixture.yaml", _ONE_ROUTE + _SITES)
        project.write("test_body.py", _LATE)
        run = project.launch(
            "test_body.py", "fixture.yaml", _serials(project, 2), {"PYTEST_ADDOPTS": "-s"}
        )
        code, text = run.finish()
        assert code != 0, text
        assert "REACHED" not in text, text
        assert "did not take" in text, text
        assert "Fix: add `dmm`" in text and "Fix: add `pins`" in text, text

    def test_two_roles_of_one_resource_are_shared_though_named_apart(
        self,
        project: Project,
    ) -> None:
        resource = project.resource("AAA")
        project.station({"dmm_l": resource, "dmm_r": resource})
        project.write(
            "fixture.yaml",
            """
            connections:
              vout: {instrument_role: dmm_l, instrument_channel: "1", uut_pin: TP1}
            sites:
              - name: left
              - name: right
                connections:
                  vout: {instrument_role: dmm_r}
            """,
        )
        project.write(
            "test_body.py",
            "def test_x(request):\n    request.getfixturevalue('dmm_l')\n    print('REACHED')\n",
        )
        run = project.launch(
            "test_body.py", "fixture.yaml", _serials(project, 2), {"PYTEST_ADDOPTS": "-s"}
        )
        code, text = run.finish()
        assert code != 0 and "REACHED" not in text, text
        assert "did not take" in text, text

    def test_the_refusal_sees_two_roles_of_one_resource(self, project: Project) -> None:
        resource = project.resource("AAA")
        project.station({"dmm_l": resource, "dmm_r": resource})
        project.write(
            "fixture.yaml",
            """
            connections:
              vout: {instrument_role: dmm_l, instrument_channel: "1", uut_pin: TP1}
            sites:
              - name: left
              - name: right
                connections:
                  vout: {instrument_role: dmm_r}
            """,
        )
        project.write("test_body.py", "def test_x(instrument):\n    pass\n")
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 4, text
        assert "nothing started" in text.lower() or "Cannot start the run" in text, text
        assert "dmm_l" in text and "dmm_r" in text, text


_HOLD_THEN_SKIPPED = """
import os, time
import pytest
from pathlib import Path

SIDE = os.environ["SIDE"]
if SIDE == "0":
    def test_hold(dmm):
        Path("held").write_text("x")
        time.sleep(6)
        Path("released_at").write_text(str(time.time()))
else:
    while not Path("held").exists():
        time.sleep(0.05)

    @pytest.mark.skipif(True, reason="not on this bench")
    def test_skipped(dmm):
        pass

    def test_after():
        Path("after_at").write_text(str(time.time()))
"""


class TestASkippedTestNeverWaits:
    def test_skipif_processes(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM)
        project.write("test_body.py", _HOLD_THEN_SKIPPED)
        _both_finish(
            [
                project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
                for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
            ]
        )
        released = float((project.path / "released_at").read_text())
        after = float((project.path / "after_at").read_text())
        assert after < released, "a skipped test waited for the other process's instrument"

    def test_unmet_requires_processes(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM)
        (project.path / "sequences").mkdir()
        project.write(
            "sequences/hold.yaml", "steps:\n  - {name: hold, test: 'test_body.py::test_hold'}\n"
        )
        project.write(
            "sequences/skip.yaml",
            """
            steps:
              - {name: bad, test: 'test_body.py::test_bad', on_fail: continue}
              - {name: needs, test: 'test_body.py::test_needs', requires: [bad]}
              - {name: after, test: 'test_body.py::test_after'}
            """,
        )
        project.write(
            "test_body.py",
            """
            import time
            from pathlib import Path

            def test_hold(dmm):
                Path("held").write_text("x")
                time.sleep(6)
                Path("released_at").write_text(str(time.time()))

            def test_bad():
                while not Path("held").exists():
                    time.sleep(0.05)
                assert False

            def test_needs(dmm):
                pass

            def test_after():
                Path("after_at").write_text(str(time.time()))
            """,
        )
        first, second = _serials(project, 2)
        runs = [
            project.launch(None, "fixture.yaml", [first], args=("--sequence=hold",)),
            project.launch(None, "fixture.yaml", [second], args=("--sequence=skip",)),
        ]
        for run in runs:
            run.finish()  # the skipping sequence has a failing step: only the timing matters
        released = float((project.path / "released_at").read_text())
        after = float((project.path / "after_at").read_text())
        assert after < released, "a step skipped for an unmet requires: waited for the instrument"


# Every reservation is slow, so a site that took its things in another order than the other
# would hold one while it waits for the other: the sites would wait for each other for ever.
_SLOW_RESERVATIONS = """
import time
from testerkit.instruments.pool import InstrumentPool

_reserve = InstrumentPool.reserve


def _slow(self, *args, **kwargs):
    result = _reserve(self, *args, **kwargs)
    time.sleep(1.0)
    return result


InstrumentPool.reserve = _slow
"""
# The sides ask for the two instruments in opposite order.
_ASKED_OPPOSITE = """
import os

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))

if SIDE == "0":
    def test_both(dmm, psu):
        pass
else:
    def test_both(psu, dmm):
        pass
"""


class TestEveryTestTakesInOneOrder:
    def _write(self, project: Project, fixture: str) -> None:
        project.station({"dmm": project.resource("AAA"), "psu": project.resource("ZZZ")})
        project.write(
            "fixture.yaml",
            fixture,
        )
        project.write("conftest.py", _SLOW_RESERVATIONS)
        project.write("test_body.py", _ASKED_OPPOSITE)

    _TWO_DIRECT = """
connections:
  vdmm: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
  vpsu: {instrument_role: psu, instrument_channel: "1", uut_pin: TP2}
"""

    def test_sites(self, project: Project) -> None:
        self._write(project, self._TWO_DIRECT + _SITES)
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish(
            timeout=45
        )
        assert code == 0, text

    def test_processes(self, project: Project) -> None:
        self._write(project, self._TWO_DIRECT)
        _both_finish(
            [
                project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
                for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
            ]
        )


# The first site reserves the route's channel, then waits before it closes it; the second needs
# the whole switch and must not get it in between.
_CLOSE_LATE = """
import os, time
from pathlib import Path

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))

if SIDE == "0":
    def test_route(routes):
        Path("started.txt").write_text("x")
        time.sleep(3)
        with routes.for_pin("TP1"):
            pass
        Path("route_done_at.txt").write_text(str(time.time()))
else:
    deadline = time.time() + 60
    while not Path("started.txt").exists() and time.time() < deadline:
        time.sleep(0.05)

    def test_whole(mux):
        Path("whole_at.txt").write_text(str(time.time()))
"""


class TestChannelsAreReservedBeforeTheRouteCloses:
    def _check(self, project: Project) -> None:
        done = float((project.path / "route_done_at.txt").read_text())
        whole = float((project.path / "whole_at.txt").read_text())
        assert whole >= done - 0.05, "the whole switch was taken while the route was reserved"

    def test_sites(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA"), "mux": project.resource("MMM")})
        project.write("fixture.yaml", _ONE_ROUTE + _SITES)
        project.write("test_body.py", _CLOSE_LATE)
        _both_finish([project.launch("test_body.py", "fixture.yaml", _serials(project, 2))])
        self._check(project)

    def test_processes(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA"), "mux": project.resource("MMM")})
        project.write("fixture.yaml", _ONE_ROUTE)
        project.write("test_body.py", _CLOSE_LATE)
        _both_finish(
            [
                project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
                for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
            ]
        )
        self._check(project)


def _two_names_for_one_switch(project: Project) -> None:
    shared = project.resource("MMM")
    project.station({"dmm": project.resource("AAA"), "mux_a": shared, "mux_b": shared})


class TestOnlyWhatCouldNotBeSeenIsRefused:
    def test_pins_with_two_role_names_for_one_switch(self, project: Project) -> None:
        _two_names_for_one_switch(project)
        project.write("fixture.yaml", _TWO_ROLES_ONE_SWITCH + _SITES)
        project.write(
            "test_body.py",
            "def test_x(pins, routes):\n"
            "    with routes.for_pin('TP1'):\n"
            "        pins['TP1'].instrument.read()\n",
        )
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text

    def test_a_late_request_for_a_second_name_of_a_held_resource(self, project: Project) -> None:
        resource = project.resource("AAA")
        project.station({"dmm": resource, "dmm2": resource})
        project.write(
            "fixture.yaml",
            """
            connections:
              v: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
              w: {instrument_role: dmm2, instrument_channel: "2", uut_pin: TP2}
            """
            + _SITES,
        )
        project.write(
            "test_body.py", "def test_x(dmm, request):\n    request.getfixturevalue('dmm2')\n"
        )
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text

    def test_a_mocked_role_the_test_does_not_take(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM + _SITES)
        project.write(
            "test_body.py",
            """
            import pytest

            @pytest.fixture
            def reads():
                return 1

            @pytest.mark.testerkit_mocks([{"target": "dmm.read", "return_value": 5.0}])
            def test_x(reads):
                pass
            """,
        )
        code, text = project.launch(
            "test_body.py", "fixture.yaml", _serials(project, 2), args=("--mock-instruments",)
        ).finish()
        assert code == 0, text


_EVERY_WAY = """
import pytest
from testerkit.execution._state import get_instrument_pool


@pytest.fixture
def rig(dmm):
    return dmm


@pytest.mark.parametrize("v", [1, 2])
def test_role_argument(dmm, v):
    assert dmm.read() == 1.0


def test_through_a_fixture(rig):
    assert rig.read() == 1.0


def test_pins(pins, routes):
    with routes.for_pin("TP1"):
        assert pins["TP1"].instrument.read() == 1.0


def test_routes(routes):
    with routes.for_pin("TP2"):
        pass


@pytest.mark.testerkit_connections(["va"])
def test_marker(context, routes):
    for _ in context.connections:
        with routes.for_pin("TP1"):
            pass


def test_two_names_for_one_switch(mux_a, mux_b):
    assert mux_a is not None and mux_b is not None


@pytest.mark.flaky(reruns=1)
def test_rerun(dmm):
    assert dmm.read() == 1.0


def test_a_repointed_role(dmm):
    assert dmm.read() == 1.0


@pytest.fixture(scope="class")
def held(dmm):
    yield dmm
    assert get_instrument_pool().holds_reservation("dmm"), "the class fixture's teardown lost it"


@pytest.fixture(scope="class")
def held_pins(pins):
    return pins


class TestAClassFixtureTakesAnInstrument:
    def test_one(self, held):
        assert held.read() == 1.0

    def test_two(self, held, held_pins, routes):
        with routes.for_pin("TP1"):
            assert held_pins["TP1"].instrument.read() == 1.0


"""
_EVERY_SEQUENCE = """
steps:
  - {name: role_argument, test: 'test_body.py::test_role_argument', params: {}}
  - {name: through_a_fixture, test: 'test_body.py::test_through_a_fixture'}
  - {name: pins, test: 'test_body.py::test_pins'}
  - {name: routes, test: 'test_body.py::test_routes'}
  - {name: two_names, test: 'test_body.py::test_two_names_for_one_switch'}
  - {name: repointed, test: 'test_body.py::test_a_repointed_role', roles: {dmm: dmm_b}}
"""


class TestNoOrdinaryWayOfTakingAnInstrumentIsRefused:
    def test_plain_tests(self, project: Project) -> None:
        shared = project.resource("MMM")
        project.station({"dmm": project.resource("AAA"), "mux_a": shared, "mux_b": shared})
        project.write("fixture.yaml", _TWO_ROLES_ONE_SWITCH + _SITES)
        project.write(
            "test_body.py",
            _EVERY_WAY.replace("def test_a_repointed_role", "def _unused_repointed"),
        )
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text
        assert "did not take" not in text, text

    def test_a_repointed_sequence_role(self, project: Project) -> None:
        shared = project.resource("MMM")
        project.station(
            {
                "dmm": project.resource("AAA"),
                "dmm_b": project.resource("BBB"),
                "mux_a": shared,
                "mux_b": shared,
            }
        )
        project.write("fixture.yaml", _TWO_ROLES_ONE_SWITCH + _SITES)
        (project.path / "sequences").mkdir()
        project.write("sequences/every.yaml", _EVERY_SEQUENCE)
        project.write("test_body.py", _EVERY_WAY)
        run = project.launch(None, "fixture.yaml", _serials(project, 2), args=("--sequence=every",))
        code, text = run.finish()
        assert code == 0, text
        assert "did not take" not in text, text


class TestAStepsRoleMappingDoesNotSwitchTheGuardOff:
    def test_a_late_request_for_a_repointed_role_is_refused(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA"), "dmm_b": project.resource("BBB")})
        project.write("fixture.yaml", _REPOINT_FIXTURE + _SITES)
        (project.path / "sequences").mkdir()
        project.write(
            "sequences/sub.yaml",
            "steps:\n  - {name: uses, test: 'test_body.py::test_uses'}\n"
            "  - {name: late, test: 'test_body.py::test_late'}\n",
        )
        project.write(
            "sequences/top.yaml", "steps:\n  - {name: c, sequence: sub, roles: {dmm: dmm_b}}\n"
        )
        project.write(
            "test_body.py",
            """
            def test_uses(dmm):
                dmm.read()

            def test_late(request):
                for role in ("dmm", "dmm_b"):
                    request.getfixturevalue(role).read()
                    print("REACHED", role)
            """,
        )
        run = project.launch(
            None,
            "fixture.yaml",
            _serials(project, 2),
            {"PYTEST_ADDOPTS": "-s"},
            args=("--sequence=top",),
        )
        code, text = run.finish()
        assert "REACHED" not in text and "did not take" in text, text
