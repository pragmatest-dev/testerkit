"""A test reserves what it takes once for the whole step, and a class keeps only what it names.

Real two-site runs (the orchestrator serves the shared instruments) and independent pytest
processes (file locks). Each site writes ``<site> <what>`` lines to ``trace.log``; a step's
variants and retries are contiguous for a site when no other site's line comes between them.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from tests.test_execution.test_class_fixture_hold import (
    _PREAMBLE,
    _blocks,
    _trace,
)
from tests.test_execution.test_class_fixture_hold import (
    GAP_CONFTEST as _GAP,
)
from tests.test_execution.test_reserve_before_setup import (
    _ONE_DMM,
    _SITES,
    Project,
    _serials,
)

_TWO = """
connections:
  v1: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
  v2: {instrument_role: psu, instrument_channel: "1", uut_pin: TP2}
"""


# Site 1's first test does not start until site 0 is inside its first one, and site 0 stays
# inside it until site 1's test has started (and so is waiting for what site 0 reserved).
_MEET = (
    _GAP
    + """
import os
from pathlib import Path

def pytest_runtest_logstart(nodeid, location):
    side = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))
    if side == "1" and nodeid.endswith("::test_x"):
        for _ in range(600):
            if Path("first_started").exists():
                break
            time.sleep(0.1)
        Path("second_started").write_text("x")
"""
)
_FIRST = """
def first_inside():
    open("first_started", "w").write("x")
    for _ in range(600):
        if os.path.exists("second_started"):
            break
        time.sleep(0.1)
    time.sleep(0.6)
"""


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path, uuid4().hex[:8])


def _run_sites(
    project: Project, body: str, fixture: str = _ONE_DMM, *args: str, expect: int = 0
) -> tuple[list[str], str]:
    project.station({"dmm": project.resource("AAA"), "psu": project.resource("ZZZ")})
    project.write("fixture.yaml", fixture + _SITES)
    project.write("test_body.py", _PREAMBLE + body)
    project.write("conftest.py", _MEET if "first_inside" in body else _GAP)
    code, text = project.launch(
        "test_body.py", "fixture.yaml", _serials(project, 2), args=args
    ).finish()
    assert code == expect, text
    return _trace(project), text


def _run_processes(project: Project, body: str, fixture: str = _ONE_DMM) -> list[str]:
    project.station({"dmm": project.resource("AAA"), "psu": project.resource("ZZZ")})
    project.write("fixture.yaml", fixture)
    project.write("test_body.py", _PREAMBLE + body)
    project.write("conftest.py", _MEET if "first_inside" in body else _GAP)
    runs = [
        project.launch("test_body.py", "fixture.yaml", [serial], {"SIDE": side})
        for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
    ]
    for run in runs:
        code, text = run.finish()
        assert code == 0, text
    return _trace(project)


_SWEEPS = {
    "testerkit_sweeps": """
@pytest.mark.testerkit_sweeps([{"v": [1, 2, 3]}])
def test_swept(dmm, v):
    mark(f"v{v}"); time.sleep(0.3)
""",
    "parametrize": """
@pytest.mark.parametrize("v", [1, 2, 3])
def test_swept(dmm, v):
    mark(f"v{v}"); time.sleep(0.3)
""",
}


class TestASweptTestIsContiguousPerSite:
    @pytest.mark.parametrize("kind", list(_SWEEPS))
    def test_sites(self, project: Project, kind: str) -> None:
        lines, _ = _run_sites(project, _SWEEPS[kind])
        assert len(lines) == 6, lines
        assert len(_blocks(lines)) == 2, f"another site got in between the values: {lines}"

    def test_processes(self, project: Project) -> None:
        lines = _run_processes(project, _SWEEPS["parametrize"])
        assert len(_blocks(lines)) == 2, f"another site got in between the values: {lines}"

    def test_a_sequence_sweep(self, project: Project) -> None:
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM + _SITES)
        project.write(
            "test_body.py",
            _PREAMBLE + "def test_swept(dmm, v):\n    mark(f'v{v}'); time.sleep(0.3)\n",
        )
        project.write("conftest.py", _GAP)
        (project.path / "sequences").mkdir()
        project.write(
            "sequences/swept.yaml",
            "steps:\n  - name: swept\n    test: 'test_body.py::test_swept'\n"
            "    sweeps:\n      - v: [1, 2, 3]\n",
        )
        code, text = project.launch(
            None, "fixture.yaml", _serials(project, 2), args=("--sequence=swept",)
        ).finish()
        assert code == 0, text
        lines = _trace(project)
        assert len(lines) == 6, lines
        assert len(_blocks(lines)) == 2, f"another site got in between the values: {lines}"


_RETRIED = """
@pytest.mark.flaky(reruns=2)
def test_flaky(dmm):
    counter = f"tries_{SIDE}"
    tries = int(open(counter).read()) if os.path.exists(counter) else 0
    open(counter, "w").write(str(tries + 1))
    mark(f"try{tries}"); time.sleep(0.3)
    assert tries == 2
"""
_RETRIED_SWEPT = """
@pytest.mark.flaky(reruns=1)
@pytest.mark.parametrize("v", [1, 2])
def test_flaky(dmm, v):
    counter = f"tries_{SIDE}_{v}"
    tries = int(open(counter).read()) if os.path.exists(counter) else 0
    open(counter, "w").write(str(tries + 1))
    mark(f"v{v}try{tries}"); time.sleep(0.3)
    assert tries == 1
"""


class TestRetriesAreContiguousPerSite:
    def test_sites(self, project: Project) -> None:
        lines, _ = _run_sites(project, _RETRIED)
        assert len(lines) == 6, lines
        assert len(_blocks(lines)) == 2, f"another site got in between the tries: {lines}"

    def test_processes(self, project: Project) -> None:
        lines = _run_processes(project, _RETRIED)
        assert len(_blocks(lines)) == 2, f"another site got in between the tries: {lines}"

    def test_swept_and_retried(self, project: Project) -> None:
        lines, _ = _run_sites(project, _RETRIED_SWEPT)
        assert len(lines) == 8, lines
        assert len(_blocks(lines)) == 2, f"another site got in between: {lines}"


# Site 0 keeps the psu for its class (usefixtures) and its tests take the dmm one at a time;
# site 1 starts later with a test that takes only the dmm, then one that takes the psu.
_CLASS_KEEPS_WHAT_IT_NAMES = (
    _FIRST
    + """
if SIDE == "0":
    @pytest.mark.usefixtures("psu")
    class TestHold:
        def test_a(self, dmm):
            mark("a"); first_inside()
        def test_b(self, dmm):
            mark("b")
else:
    def test_x(dmm):
        mark("x")
    def test_p(psu):
        mark("p")
"""
)


class TestAClassKeepsOnlyWhatItNames:
    def test_sites(self, project: Project) -> None:
        lines, _ = _run_sites(project, _CLASS_KEEPS_WHAT_IT_NAMES, _TWO)
        assert [line.split()[1] for line in lines] == ["a", "x", "b", "p"], lines

    def test_processes(self, project: Project) -> None:
        lines = _run_processes(project, _CLASS_KEEPS_WHAT_IT_NAMES, _TWO)
        assert [line.split()[1] for line in lines] == ["a", "x", "b", "p"], lines


_CLASS_FIXTURE_KEEPS_ITS_INSTRUMENT = (
    _FIRST
    + """
if SIDE == "0":
    @pytest.fixture(scope="class")
    def rig(psu):
        yield psu

    class TestHold:
        def test_a(self, rig, dmm):
            mark("a"); first_inside()
        def test_b(self, rig, dmm):
            mark("b")
else:
    def test_x(dmm):
        mark("x")
    def test_p(psu):
        mark("p")
"""
)


class TestAClassFixtureKeepsWhatItUsesAndNoMore:
    def test_sites(self, project: Project) -> None:
        lines, _ = _run_sites(project, _CLASS_FIXTURE_KEEPS_ITS_INSTRUMENT, _TWO)
        assert [line.split()[1] for line in lines] == ["a", "x", "b", "p"], lines

    def test_processes(self, project: Project) -> None:
        lines = _run_processes(project, _CLASS_FIXTURE_KEEPS_ITS_INSTRUMENT, _TWO)
        assert [line.split()[1] for line in lines] == ["a", "x", "b", "p"], lines


# What a swept test of a class reserves is its own, per value, while the class sweep runs
# condition by condition: test_a of the first condition and of the second are not neighbours.
_CLASS_SWEEP = (
    _FIRST
    + """
if SIDE == "0":
    @pytest.mark.testerkit_sweeps([{"v": [1, 2]}])
    class TestHold:
        def test_a(self, dmm, v):
            mark(f"a{v}")
            if v == 1:
                first_inside()
        def test_b(self, v):
            mark(f"b{v}")
else:
    def test_x(dmm):
        mark("x")
"""
)


class TestStepsOfAnInterleavedSweepReserveWhenTheyRun:
    def test_sites(self, project: Project) -> None:
        lines, _ = _run_sites(project, _CLASS_SWEEP, _TWO)
        # The class sweep runs a1 b1 a2 b2. The dmm is reserved by test_a alone, so the other
        # site gets it after a1 and is not kept out until a2.
        assert [line.split()[1] for line in lines] == ["a1", "x", "b1", "a2", "b2"], lines


_STEP_SKIPS_AND_FAILS = """
@pytest.mark.parametrize("v", [1, 2, 3])
def test_swept(dmm, v):
    mark(f"v{v}"); time.sleep(0.3)
    {action}
"""


class TestWhatEndsASweepReleases:
    """After each of these a site that waits runs at once, instead of waiting for a hold that
    nobody gives back."""

    @pytest.mark.parametrize(
        ("action", "expected"),
        [
            ("assert v != 2", 6),  # a failure in the middle: the sweep goes on
            ("pytest.skip('no') if v == 2 else None", 6),  # a skip in the middle
        ],
    )
    def test_the_sweep_goes_on_and_releases(
        self, project: Project, action: str, expected: int
    ) -> None:
        body = _STEP_SKIPS_AND_FAILS.replace("{action}", action)
        lines, _ = _run_sites(project, body, expect=0 if "skip" in action else 1)
        assert len(lines) == expected, lines
        assert len(_blocks(lines)) == 2, f"another site got in between the values: {lines}"

    def test_a_skipped_variant_by_mark_neither_holds_nor_releases_early(
        self, project: Project
    ) -> None:
        body = """
@pytest.mark.parametrize("v", [
    1,
    pytest.param(2, marks=pytest.mark.skip(reason="no")),
    3,
])
def test_swept(dmm, v):
    mark(f"v{v}"); time.sleep(0.3)
"""
        lines, _ = _run_sites(project, body)
        assert len(lines) == 4, lines
        assert len(_blocks(lines)) == 2, f"another site got in between the values: {lines}"

    def test_a_deselected_variant_neither_holds_nor_releases_early(self, project: Project) -> None:
        lines, _ = _run_sites(project, _SWEEPS["parametrize"], _ONE_DMM, "-k", "not 2")
        assert len(lines) == 4, lines
        assert len(_blocks(lines)) == 2, f"another site got in between the values: {lines}"

    def test_x_stops_the_sweep_and_releases(self, project: Project) -> None:
        body = (
            _STEP_SKIPS_AND_FAILS.replace("{action}", "assert v != 2")
            + """
def test_after(dmm):
    mark("after")
"""
        )
        lines, _ = _run_sites(project, body, _ONE_DMM, "-x", expect=1)
        # Each site stops after its second value; the first to fail lets the other in.
        assert not any(line.endswith("after") or line.endswith("v3") for line in lines), lines
        assert len(lines) == 4, lines

    def test_a_stop_in_the_middle_releases(self, project: Project) -> None:
        body = """
@pytest.mark.parametrize("v", [1, 2, 3])
def test_swept(dmm, v):
    mark(f"v{v}")
    if SIDE == "0" and v == 2:
        raise KeyboardInterrupt
    time.sleep(0.3)
"""
        project.station({"dmm": project.resource("AAA")})
        project.write("fixture.yaml", _ONE_DMM + _SITES)
        project.write("test_body.py", _PREAMBLE + body)
        project.write("conftest.py", _MEET if "first_inside" in body else _GAP)
        run = project.launch("test_body.py", "fixture.yaml", _serials(project, 2))
        _, text = run.finish()
        lines = _trace(project)
        # Site 0 stopped at its second value; site 1 was not left waiting for it.
        assert "site[1]" in text and sum(1 for line in lines if line.startswith("1 ")) == 3, (
            lines,
            text,
        )
