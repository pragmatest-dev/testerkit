"""A test reserves what it takes once for the whole step, and a class keeps only what it names.

Real two-site runs (the orchestrator serves the shared instruments) and independent pytest
processes (file locks). Each site writes ``<site> <scenario>:<what>`` lines to ``trace.log``; a
step's variants and retries are contiguous for a site when no other site's line comes between
them. A run is expensive, so each module-scoped run holds many scenarios, each asserted by its
own test from the lines it wrote.
"""

from __future__ import annotations

from dataclasses import dataclass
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
    _SITES,
    Project,
    _serials,
)

# Every test here reads the two module-wide runs below (~45 s each): one worker builds them once.
pytestmark = pytest.mark.xdist_group("step_reservation")

_TWO = """
connections:
  v1: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
  v2: {instrument_role: psu, instrument_channel: "1", uut_pin: TP2}
"""

# A class scenario: site 1's ``test_x_<scenario>`` does not start until site 0 is inside its
# first test of the class, and site 0 stays inside it until site 1's test has started (and so is
# waiting for what site 0 reserved).
_MEET = (
    _GAP
    + """
import os
from pathlib import Path

def pytest_runtest_logstart(nodeid, location):
    side = os.environ.get("_TESTERKIT_SITE_INDEX", os.environ.get("SIDE", "0"))
    if side == "1" and "::test_x_" in nodeid:
        scenario = nodeid.split("::test_x_")[1]
        for _ in range(600):
            if Path(f"first_started_{scenario}").exists():
                break
            time.sleep(0.1)
        Path(f"second_started_{scenario}").write_text("x")
"""
)

_BODY = """
def first_inside(scenario):
    open(f"first_started_{scenario}", "w").write("x")
    for _ in range(600):
        if os.path.exists(f"second_started_{scenario}"):
            break
        time.sleep(0.1)
    time.sleep(0.6)


@pytest.mark.testerkit_sweeps([{"v": [1, 2, 3]}])
def test_a_sweep(dmm, v):
    mark(f"sweep:v{v}"); time.sleep(0.3)


@pytest.mark.parametrize("v", [1, 2, 3])
def test_b_parametrized(dmm, v):
    mark(f"param:v{v}"); time.sleep(0.3)


@pytest.mark.flaky(reruns=2)
def test_c_retried(dmm):
    counter = f"tries_{SIDE}"
    tries = int(open(counter).read()) if os.path.exists(counter) else 0
    open(counter, "w").write(str(tries + 1))
    mark(f"retry:try{tries}"); time.sleep(0.3)
    assert tries == 2


@pytest.mark.flaky(reruns=1)
@pytest.mark.parametrize("v", [1, 2])
def test_d_swept_and_retried(dmm, v):
    counter = f"tries_{SIDE}_{v}"
    tries = int(open(counter).read()) if os.path.exists(counter) else 0
    open(counter, "w").write(str(tries + 1))
    mark(f"both:v{v}try{tries}"); time.sleep(0.3)
    assert tries == 1


@pytest.mark.parametrize("v", [1, 2, 3])
def test_e_fails_in_the_middle(dmm, v):
    mark(f"fail:v{v}"); time.sleep(0.3)
    assert v != 2


@pytest.mark.parametrize("v", [1, 2, 3])
def test_f_skips_in_the_middle(dmm, v):
    mark(f"skip:v{v}"); time.sleep(0.3)
    if v == 2:
        pytest.skip("no")


@pytest.mark.parametrize("v", [
    1,
    pytest.param(2, marks=pytest.mark.skip(reason="no")),
    3,
])
def test_g_skip_mark(dmm, v):
    mark(f"mark:v{v}"); time.sleep(0.3)


@pytest.mark.parametrize("v", [1, 2, 3])
def test_h_deselected(dmm, v):
    mark(f"desel:v{v}"); time.sleep(0.3)


# A skipif whose answer changes between evaluations: it is true for the second value only once
# the first has run. The step reserved for every value at its first run, so the skip costs time
# and nothing else.
@pytest.mark.parametrize("v", [
    pytest.param(
        v,
        marks=pytest.mark.skipif(
            f"os.path.exists('flip_{SIDE}') and {v} == 2", reason="the answer changed"
        ),
    )
    for v in (1, 2, 3)
])
def test_i_skipif_that_changes(dmm, v):
    open(f"flip_{SIDE}", "w").write("x")
    mark(f"flip:v{v}"); time.sleep(0.3)


# Site 0 keeps the psu for its class (usefixtures) and its tests take the dmm one at a time;
# site 1 starts later with a test that takes only the dmm, then one that takes the psu.
if SIDE == "0":
    @pytest.mark.usefixtures("psu")
    class TestHoldNamed:
        def test_a(self, dmm):
            mark("named:a"); first_inside("named")
        def test_b(self, dmm):
            mark("named:b")
else:
    def test_x_named(dmm):
        mark("named:x")
    def test_p_named(psu):
        mark("named:p")

# The same with a class-scoped fixture that takes the psu.
if SIDE == "0":
    @pytest.fixture(scope="class")
    def rig(psu):
        yield psu

    class TestHoldFixture:
        def test_a(self, rig, dmm):
            mark("fixture:a"); first_inside("fixture")
        def test_b(self, rig, dmm):
            mark("fixture:b")
else:
    def test_x_fixture(dmm):
        mark("fixture:x")
    def test_p_fixture(psu):
        mark("fixture:p")

# What a swept test of a class reserves is its own, per value, while the class sweep runs
# condition by condition: test_a of the first condition and of the second are not neighbours.
if SIDE == "0":
    @pytest.mark.testerkit_sweeps([{"v": [1, 2]}])
    class TestHoldSweep:
        def test_a(self, dmm, v):
            mark(f"cls:a{v}")
            if v == 1:
                first_inside("cls")
        def test_b(self, v):
            mark(f"cls:b{v}")
else:
    def test_x_cls(dmm):
        mark("cls:x")


# One class whose methods take different instruments, against a second site that takes them in
# the opposite order. A class keeps only what it names (nothing here), and each method is its own
# step, so neither site holds one instrument while it waits for the other.
class TestMix:
    if SIDE == "0":
        def test_a(self, dmm):
            mark("mix:a0"); time.sleep(0.3)
        def test_b(self, psu):
            mark("mix:b0"); time.sleep(0.3)
    else:
        def test_a(self, psu):
            mark("mix:a1"); time.sleep(0.3)
        def test_b(self, dmm):
            mark("mix:b1"); time.sleep(0.3)


# Last: a stop in the middle of site 0's sweep must not leave site 1 waiting.
@pytest.mark.parametrize("v", [1, 2, 3])
def test_z_stop(dmm, v):
    mark(f"stop:v{v}")
    if SIDE == "0" and v == 2:
        raise KeyboardInterrupt
    time.sleep(0.3)
"""


@dataclass
class Traced:
    """What one shared run wrote, by scenario."""

    lines: list[str]
    text: str

    def of(self, scenario: str) -> list[str]:
        """The lines of *scenario*, as ``<site> <what>``."""
        return [
            line.replace(f"{scenario}:", "", 1)
            for line in self.lines
            if line.split()[1].startswith(f"{scenario}:")
        ]


def _project(tmp_path_factory: pytest.TempPathFactory) -> Project:
    project = Project(tmp_path_factory.mktemp("step"), uuid4().hex[:8])
    project.station({"dmm": project.resource("AAA"), "psu": project.resource("ZZZ")})
    return project


@pytest.fixture(scope="module")
def sites_run(tmp_path_factory: pytest.TempPathFactory) -> Traced:
    """Two sites of one run (the orchestrator serves the instruments) run every scenario."""
    project = _project(tmp_path_factory)
    project.write("fixture.yaml", _TWO + _SITES)
    project.write("test_body.py", _PREAMBLE + _BODY)
    project.write("conftest.py", _MEET)
    run = project.launch(
        "test_body.py",
        "fixture.yaml",
        _serials(project, 2),
        args=("--deselect=test_body.py::test_h_deselected[2]",),
    )
    _, text = run.finish(timeout=400)
    return Traced(_trace(project), text)


@pytest.fixture(scope="module")
def processes_run(tmp_path_factory: pytest.TempPathFactory) -> Traced:
    """Two independent pytest processes (file locks) run every scenario."""
    project = _project(tmp_path_factory)
    project.write("fixture.yaml", _TWO)
    project.write("test_body.py", _PREAMBLE + _BODY)
    project.write("conftest.py", _MEET)
    runs = [
        project.launch(
            "test_body.py",
            "fixture.yaml",
            [serial],
            {"SIDE": side},
            ("--deselect=test_body.py::test_h_deselected[2]",),
        )
        for serial, side in zip(_serials(project, 2), ("0", "1"), strict=True)
    ]
    texts = [run.finish(timeout=400)[1] for run in runs]
    return Traced(_trace(project), "\n".join(texts))


_SEQUENCE_BODY = """
@pytest.mark.parametrize("v", [1, 2, 3])
def test_swept(dmm, v):
    mark(f"swept:v{v}"); time.sleep(0.3)


@pytest.mark.parametrize("v", [1, 2, 3])
def test_fails(dmm, v):
    mark(f"fails:v{v}"); time.sleep(0.3)
    assert v != 2


def test_after(dmm):
    mark("after:x")


def test_held_a(dmm):
    mark("held:a"); time.sleep(0.3)


def test_held_b(dmm):
    mark("held:b"); time.sleep(0.3)


def test_held_c(psu):
    mark("held:c"); time.sleep(0.3)
"""


@pytest.fixture(scope="module")
def sequence_run(tmp_path_factory: pytest.TempPathFactory) -> Traced:
    """Two sites run a sequence with a swept step, then a step that fails at its second value
    and stops the run (``-x``), then a step that must not run."""
    project = _project(tmp_path_factory)
    project.write("fixture.yaml", _TWO + _SITES)
    project.write("test_body.py", _PREAMBLE + _SEQUENCE_BODY)
    project.write("conftest.py", _GAP)
    (project.path / "sequences").mkdir()
    project.write(
        "sequences/swept.yaml",
        "steps:\n"
        "  - name: swept\n    test: 'test_body.py::test_swept'\n    sweeps:\n      - v: [1, 2, 3]\n"
        "  - name: held\n    sequence: held_calls\n"
        "  - name: fails\n    test: 'test_body.py::test_fails'\n    sweeps:\n      - v: [1, 2, 3]\n"
        "  - name: after\n    test: 'test_body.py::test_after'\n",
    )
    project.write(
        "sequences/held_calls.yaml",
        "reserve: [psu]\n"
        "steps:\n"
        "  - name: a\n    test: 'test_body.py::test_held_a'\n"
        "  - name: b\n    test: 'test_body.py::test_held_b'\n"
        "  - name: c\n    test: 'test_body.py::test_held_c'\n",
    )
    run = project.launch(
        None, "fixture.yaml", _serials(project, 2), args=("--sequence=swept", "-x")
    )
    _, text = run.finish(timeout=300)
    return Traced(_trace(project), text)


def _contiguous(lines: list[str], count: int) -> None:
    assert len(lines) == count, lines
    assert len(_blocks(lines)) == 2, f"another site got in between: {lines}"


@pytest.fixture(params=["sites_run", "processes_run"])
def run(request: pytest.FixtureRequest) -> Traced:
    return request.getfixturevalue(request.param)


class TestAStepIsContiguousPerSite:
    def test_testerkit_sweeps(self, run: Traced) -> None:
        _contiguous(run.of("sweep"), 6)

    def test_parametrize(self, run: Traced) -> None:
        _contiguous(run.of("param"), 6)

    def test_retries(self, run: Traced) -> None:
        _contiguous(run.of("retry"), 6)

    def test_swept_and_retried(self, run: Traced) -> None:
        _contiguous(run.of("both"), 8)

    def test_a_sequence_sweep(self, sequence_run: Traced) -> None:
        _contiguous(sequence_run.of("swept"), 6)

    def test_a_called_sequence_keeps_what_it_reserves_for_its_steps(
        self, sequence_run: Traced
    ) -> None:
        # Two steps take only the dmm and a third the psu; the call reserves the psu, so the
        # other site's call waits for the whole call instead of taking the dmm between steps.
        _contiguous(sequence_run.of("held"), 6)


class TestWhatEndsASweepReleases:
    """After each of these a site that waits runs at once, instead of waiting for a hold that
    nobody gives back."""

    def test_a_failure_in_the_middle_goes_on(self, run: Traced) -> None:
        _contiguous(run.of("fail"), 6)

    def test_a_skip_in_the_middle_goes_on(self, run: Traced) -> None:
        _contiguous(run.of("skip"), 6)

    def test_a_skipped_variant_by_mark_neither_holds_nor_releases_early(self, run: Traced) -> None:
        _contiguous(run.of("mark"), 4)

    def test_a_skipif_that_changes_its_answer_neither_holds_nor_releases_early(
        self, run: Traced
    ) -> None:
        _contiguous(run.of("flip"), 4)

    def test_a_deselected_variant_neither_holds_nor_releases_early(self, run: Traced) -> None:
        _contiguous(run.of("desel"), 4)

    def test_x_stops_the_sweep_and_releases(self, sequence_run: Traced) -> None:
        # Each site stops after its second value; the first to fail lets the other in.
        assert len(sequence_run.of("fails")) == 4, sequence_run.lines
        assert sequence_run.of("after") == [], sequence_run.lines

    def test_a_stop_in_the_middle_releases(self, run: Traced) -> None:
        # Site 0 stopped at its second value; site 1 was not left waiting for it.
        stopped = run.of("stop")
        assert sum(1 for line in stopped if line.startswith("1 ")) == 3, (stopped, run.text)


class TestAClassKeepsOnlyWhatItNames:
    def test_methods_taking_opposite_instruments_do_not_wait_on_each_other(
        self, run: Traced
    ) -> None:
        assert sorted(line.split()[1] for line in run.of("mix")) == ["a0", "a1", "b0", "b1"], (
            run.lines
        )

    def test_named_in_usefixtures(self, run: Traced) -> None:
        assert [line.split()[1] for line in run.of("named")] == ["a", "x", "b", "p"], run.lines

    def test_a_class_fixture_keeps_what_it_uses_and_no_more(self, run: Traced) -> None:
        assert [line.split()[1] for line in run.of("fixture")] == ["a", "x", "b", "p"], run.lines

    def test_steps_of_an_interleaved_sweep_reserve_when_they_run(self, run: Traced) -> None:
        # The class sweep runs a1 b1 a2 b2. The dmm is reserved by test_a alone, so the other
        # site gets it after a1 and is not kept out until a2.
        assert [line.split()[1] for line in run.of("cls")] == ["a1", "x", "b1", "a2", "b2"], (
            run.lines
        )
