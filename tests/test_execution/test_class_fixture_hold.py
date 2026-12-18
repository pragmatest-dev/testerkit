"""A class whose tests use a class-scoped fixture that takes an instrument holds it; a longer-lived
fixture of the user's that takes a shared instrument is refused before any site starts.

Real processes on both protection paths, as in ``test_reserve_before_setup``: the sites of one run
(the orchestrator serves the shared instruments) and independent pytest processes (file locks).
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from tests.test_execution.test_reserve_before_setup import (
    _LEFT_RIGHT,
    _ONE_DMM,
    _RIGHT_OVERRIDE,
    _SITES,
    Project,
    _serials,
)

_PREAMBLE = """
import os, time
import pytest

SIDE = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))


def mark(what):
    with open("trace.log", "a") as handle:
        handle.write(f"{SIDE} {what}\\n")

"""
# Each variant: how the class fixture is defined and requested (a test that takes the fixture
# by argument, through usefixtures, autouse, other fixtures, pins or fixture_manager).
_VARIANTS = {
    "argument": """
@pytest.fixture(scope="class")
def rig(dmm):
    yield dmm
    mark("down")
    time.sleep(0.3)

class TestHold:
    def test_a(self, rig):
        mark("a"); time.sleep(0.7)
    def test_b(self, rig):
        mark("b")
""",
    "usefixtures": """
@pytest.fixture(scope="class")
def rig(dmm):
    yield dmm
    mark("down")
    time.sleep(0.3)

@pytest.mark.usefixtures("rig")
class TestHold:
    def test_a(self):
        mark("a"); time.sleep(0.7)
    def test_b(self):
        mark("b")
""",
    "autouse": """
@pytest.fixture(scope="class", autouse=True)
def rig(dmm):
    yield dmm
    mark("down")
    time.sleep(0.3)

class TestHold:
    def test_a(self):
        mark("a"); time.sleep(0.7)
    def test_b(self):
        mark("b")
""",
    "through_fixtures": """
@pytest.fixture(scope="class")
def base(dmm):
    yield dmm
    mark("down")
    time.sleep(0.3)

@pytest.fixture(scope="class")
def rig(base):
    return base

class TestHold:
    def test_a(self, rig):
        mark("a"); time.sleep(0.7)
    def test_b(self, rig):
        mark("b")
""",
    "pins": """
@pytest.fixture(scope="class")
def rig(pins):
    yield pins
    mark("down")
    time.sleep(0.3)

class TestHold:
    def test_a(self, rig):
        mark("a"); time.sleep(0.7)
    def test_b(self, rig):
        mark("b")
""",
    "fixture_manager": """
@pytest.fixture(scope="class")
def rig(fixture_manager):
    yield fixture_manager
    mark("down")
    time.sleep(0.3)

class TestHold:
    def test_a(self, rig):
        mark("a"); time.sleep(0.7)
    def test_b(self, rig):
        mark("b")
""",
}
_NO_FIXTURE = """
class TestHold:
    def test_a(self, dmm):
        mark("a"); time.sleep(0.7)
    def test_b(self, dmm):
        mark("b")
"""
_MODULE_FIXTURE_NO_INSTRUMENT = """
@pytest.fixture(scope="class")
def label():
    return "x"

class TestHold:
    def test_a(self, dmm, label):
        mark("a"); time.sleep(0.7)
    def test_b(self, dmm, label):
        mark("b")
"""


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path, uuid4().hex[:8])


def _trace(project: Project) -> list[str]:
    return (project.path / "trace.log").read_text().split("\n")[:-1]


def _blocks(lines: list[str]) -> list[str]:
    """The sides in the order they appear, each repeat collapsed: one block per side when no
    side was interrupted by another."""
    sides: list[str] = []
    for line in lines:
        side = line.split()[0]
        if not sides or sides[-1] != side:
            sides.append(side)
    return sides


def _run_sites(project: Project, body: str, fixture: str = _ONE_DMM) -> list[str]:
    project.station({"dmm": project.resource("AAA")})
    project.write("fixture.yaml", fixture + _SITES)
    project.write("test_body.py", _PREAMBLE + body)
    code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
    assert code == 0, text
    return _trace(project)


def _run_processes(project: Project, body: str, fixture: str = _ONE_DMM) -> list[str]:
    project.station({"dmm": project.resource("AAA")})
    project.write("fixture.yaml", fixture)
    project.write("test_body.py", _PREAMBLE + body)
    runs = [
        project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
        for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
    ]
    for run in runs:
        code, text = run.finish()
        assert code == 0, text
    return _trace(project)


_WIRED = """
connections:
  vout: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
"""


class TestAClassFixtureHoldsTheInstrument:
    @pytest.mark.parametrize("variant", list(_VARIANTS))
    def test_sites(self, project: Project, variant: str) -> None:
        lines = _run_sites(project, _VARIANTS[variant], _WIRED)
        assert len(lines) == 6, lines
        assert len(_blocks(lines)) == 2, f"another site got in between the tests: {lines}"
        assert all(line.endswith("down") for line in (lines[2], lines[5])), lines

    @pytest.mark.parametrize("variant", ["argument", "autouse"])
    def test_processes(self, project: Project, variant: str) -> None:
        lines = _run_processes(project, _VARIANTS[variant], _WIRED)
        assert len(_blocks(lines)) == 2, f"another site got in between the tests: {lines}"
        assert lines[2].endswith("down") and lines[5].endswith("down"), lines


class TestAClassWithoutOneKeepsPerTestReservations:
    def test_sites(self, project: Project) -> None:
        lines = _run_sites(project, _NO_FIXTURE)
        assert len(_blocks(lines)) > 2, f"the sites did not alternate between tests: {lines}"

    def test_a_class_fixture_that_takes_no_instrument(self, project: Project) -> None:
        lines = _run_sites(project, _MODULE_FIXTURE_NO_INSTRUMENT)
        assert len(_blocks(lines)) > 2, f"the sites did not alternate between tests: {lines}"


# Opposite needs: one site's class fixture takes the dmm and its tests the psu, the other site
# the reverse. Both take both before the first test, in one order.
_OPPOSITE = """
if SIDE == "0":
    @pytest.fixture(scope="class")
    def rig(dmm):
        yield dmm
else:
    @pytest.fixture(scope="class")
    def rig(psu):
        yield psu

class TestHold:
    if SIDE == "0":
        def test_a(self, rig, psu):
            mark("a"); time.sleep(1)
        def test_b(self, rig, psu):
            mark("b")
    else:
        def test_a(self, rig, dmm):
            mark("a"); time.sleep(1)
        def test_b(self, rig, dmm):
            mark("b")
"""
_TWO = """
connections:
  v1: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
  v2: {instrument_role: psu, instrument_channel: "1", uut_pin: TP2}
"""


class TestOppositeNeedsDoNotDeadlock:
    def test_sites(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA"), "psu": project.resource("ZZZ")})
        project.write("fixture.yaml", _TWO + _SITES)
        project.write("test_body.py", _PREAMBLE + _OPPOSITE)
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text
        assert len(_blocks(_trace(project))) == 2, _trace(project)

    def test_processes(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA"), "psu": project.resource("ZZZ")})
        project.write("fixture.yaml", _TWO)
        project.write("test_body.py", _PREAMBLE + _OPPOSITE)
        runs = [
            project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
            for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
        ]
        for run in runs:
            code, text = run.finish()
            assert code == 0, text
        assert len(_blocks(_trace(project))) == 2, _trace(project)


_LONG_LIVED = """
import pytest

@pytest.fixture(scope="{scope}")
def rig(dmm):
    return dmm

def test_a(rig):
    pass

def test_b(rig):
    pass
"""


def _refused(project: Project, body: str, fixture: str = _ONE_DMM) -> str:
    project.write("fixture.yaml", fixture + _SITES)
    project.write("test_body.py", body)
    code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
    assert code != 0, text
    assert not (project.path / "trace.log").exists()
    return text


class TestALongerLivedFixtureIsRefusedWhenSitesShare:
    @pytest.mark.parametrize("scope", ["module", "package", "session"])
    def test_each_scope(self, project: Project, scope: str) -> None:
        project.station({"dmm": project.resource("AAA")})
        text = _refused(project, _LONG_LIVED.format(scope=scope))
        assert "Cannot start the run" in text, text
        assert f"rig  ({scope}-scoped fixture, takes `dmm`" in text, text
        assert "used by 2 tests" in text and "test_a" in text and "test_b" in text, text
        assert 'scope="class"' in text and "Fix:" in text, text

    def test_through_other_fixtures_and_pins(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        body = """
import pytest

@pytest.fixture(scope="session")
def board(pins):
    return pins

@pytest.fixture(scope="module")
def rig(board):
    return board

def test_a(rig):
    pass
"""
        text = _refused(project, body)
        assert "board  (session-scoped fixture" in text, text
        assert "rig  (module-scoped fixture" in text, text

    def test_two_roles_of_one_resource(self, project: Project) -> None:
        shared = project.resource("AAA")
        project.station({"dmm": shared, "dmm_b": shared})
        fixture = """
connections:
  a: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
  b: {instrument_role: dmm_b, instrument_channel: "1", uut_pin: TP2}
"""
        body = _LONG_LIVED.format(scope="session").replace("def rig(dmm)", "def rig(dmm_b)")
        text = _refused(project, body, fixture)
        assert "rig  (session-scoped fixture, takes `dmm_b`" in text, text

    def test_both_refusals_come_together(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        body = _LONG_LIVED.format(scope="session") + ("\ndef test_late(instrument):\n    pass\n")
        text = _refused(project, body)
        assert "take `instrument` or `instruments`" in text, text
        assert "session-scoped fixture" in text, text

    def test_an_unshared_instrument_is_not_refused(self, project: Project) -> None:
        project.station({"dmm_left": project.resource("AAA"), "dmm_right": project.resource("BBB")})
        project.write("fixture.yaml", _LEFT_RIGHT.replace("dmm_left", "dmm_left") + _RIGHT_OVERRIDE)
        project.write(
            "test_body.py",
            "import pytest\n\n@pytest.fixture(scope='session')\ndef rig(dmm_left):\n"
            "    return dmm_left\n\ndef test_a(rig):\n    pass\n",
        )
        project.station(
            {
                "dmm_left": project.resource("AAA"),
                "dmm_right": project.resource("BBB"),
                "mux": project.resource("MMM"),
            }
        )
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text

    def test_a_single_site_run_is_not_refused(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM)
        project.write("test_body.py", _LONG_LIVED.format(scope="session"))
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 1)).finish()
        assert code == 0, text

    def test_testerkits_own_session_fixtures_are_not_refused(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM + _SITES)
        project.write("test_body.py", "def test_a(dmm, pins):\n    pass\n")
        code, text = project.launch("test_body.py", "fixture.yaml", _serials(project, 2)).finish()
        assert code == 0, text
