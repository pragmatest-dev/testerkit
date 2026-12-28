"""A failing ``verify`` in a ``for v in vectors:`` loop follows ``on_fail``."""

from __future__ import annotations

import pytest

from tests.test_execution.inner_run import INI, Recorded, run_inner, run_pytest

pytest_plugins = ["pytester"]

_LOOP = """
import pytest

LIMIT = {"low": 1, "high": 4, "unit": "V"}
sweep = pytest.mark.testerkit_sweeps([{"vin": [3, 5, 2, 7]}])

@sweep
def test_loop(vectors, verify):
    for v in vectors:
        verify("v_rail", v["vin"], limit=LIMIT)
    print("AFTER THE LOOP")
"""

_OTHER_ENDINGS = """
tries = []

@sweep
def test_break(vectors, verify):
    for v in vectors:
        verify("v_rail", v["vin"], limit=LIMIT)
        if v["vin"] == 2:
            break

@sweep
def test_skip(vectors, verify):
    for v in vectors:
        verify("v_rail", v["vin"], limit=LIMIT)
        if v["vin"] == 2:
            pytest.skip("enough")

@sweep
def test_error(vectors, verify):
    for v in vectors:
        verify("v_rail", v["vin"], limit=LIMIT)
        if v["vin"] == 2:
            {}["gone"]

@sweep
def test_checked(vectors, verify):
    for v in vectors:
        if verify("v_rail", v["vin"], limit=LIMIT).outcome == "failed":
            continue
        print("CHECKED", v["vin"])
    verify("after", 9, limit=LIMIT)
    print("PAST THE LAST VERIFY")

@sweep
def test_empty(vectors, verify):
    for v in vectors:
        verify("v_rail", None if v["vin"] == 2 else v["vin"], limit=LIMIT)

@pytest.mark.flaky(reruns=1)
@sweep
def test_retried(vectors, verify):
    tries.append(1)
    for v in vectors:
        verify("v_rail", v["vin"] if len(tries) == 1 else 3, limit=LIMIT)
"""


def test_a_failed_limit_does_not_end_the_loop(pytester: pytest.Pytester) -> None:
    result, recorded = run_inner(pytester, _LOOP + _OTHER_ENDINGS)
    assert recorded.steps == [
        ("test_loop", "failed"),
        ("test_break", "failed"),
        ("test_skip", "failed"),
        ("test_error", "errored"),
        ("test_checked", "failed"),
        ("test_empty", "errored"),
        ("test_retried", "failed"),
        ("test_retried", "passed"),
    ]
    vectors = recorded.vectors
    assert vectors["test_loop"] == ["passed", "failed", "passed", "failed"]
    for left_early in ("test_break", "test_skip", "test_error"):
        assert vectors[left_early][:2] == ["passed", "failed"] and len(vectors[left_early]) == 3
    # An empty reading is an error, so it ends the loop; the miss before it is still listed.
    assert vectors["test_empty"] == ["passed", "failed", "errored"]
    result.assert_outcomes(failed=6, passed=1)
    lines = result.stdout.str().splitlines()
    assert any(line.endswith("AFTER THE LOOP") for line in lines)
    checked = [line[-1] for line in lines if "CHECKED " in line and "print" not in line]
    assert checked == ["3", "2"]
    # After the loop a failing verify raises again.
    assert not any(line.startswith("PAST THE LAST VERIFY") for line in lines)
    # The report points at the test's own line and names every vector that failed.
    result.stdout.fnmatch_lines(
        [
            '>*verify("v_rail", *',
            "*limits failed in the vectors loop: 2",
            "*vin=5: *",
            "*vin=7: *",
            "*KeyError*",
            "*limits failed in the vectors loop: 1",
            "*EmptyReading: verify('v_rail', ...) got no value*",
            "*limits failed in the vectors loop: 1",
            "*vin=5: *",
        ]
    )


def test_on_fail_stop_ends_the_loop(pytester: pytest.Pytester) -> None:
    (pytester.mkdir("sequences") / "seq.yaml").write_text(
        """
steps:
  - {name: goes_on, test: "test_inner.py::test_loop", on_fail: continue}
  - {name: stops, test: "test_inner.py::test_loop", on_fail: stop}
"""
    )
    _, recorded = run_inner(pytester, _LOOP, "--sequence", "seq")
    assert recorded.vectors == {
        "goes_on": ["passed", "failed", "passed", "failed"],
        "stops": ["passed", "failed"],
    }


_HOW_A_VECTOR_ENDS = """
@sweep
def test_error(vectors, verify):
    for v in vectors:
        verify("v_rail", 3, limit=LIMIT)
        if v["vin"] == 5:
            raise OSError("meter gone")

@sweep
def test_assert(vectors, verify):
    for v in vectors:
        verify("v_rail", 3, limit=LIMIT)
        assert v["vin"] != 5

@sweep
def test_caught_inside(vectors, verify):
    for v in vectors:
        verify("v_rail", 3, limit=LIMIT)
        try:
            raise OSError("meter gone")
        except OSError:
            pass

@sweep
def test_left_then_error(vectors, verify):
    for v in vectors:
        verify("v_rail", 3, limit=LIMIT)
        if v["vin"] == 5:
            break
    raise OSError("after the loop")

@sweep
def test_stopped(vectors, verify):
    for v in vectors:
        verify("v_rail", 3, limit=LIMIT)
        if v["vin"] == 5:
            raise KeyboardInterrupt
"""


def test_a_vector_is_saved_with_what_ended_it(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=_LOOP.split("@sweep")[0] + _HOW_A_VECTOR_ENDS)
    recorded = Recorded()
    with pytest.raises(KeyboardInterrupt):
        run_pytest(pytester, plugins=[recorded])
    assert recorded.vectors == {
        "test_error": ["passed", "errored"],
        "test_assert": ["passed", "failed"],
        "test_caught_inside": ["passed"] * 4,
        "test_left_then_error": ["passed", "passed"],
        "test_stopped": ["passed", "terminated"],
    }


def test_pytests_stop_at_first_failure_ends_the_loop(pytester: pytest.Pytester) -> None:
    _, recorded = run_inner(pytester, _LOOP, "-x")
    assert recorded.vectors == {"test_loop": ["passed", "failed"]}
