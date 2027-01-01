"""``limits`` and ``context.limits`` give the limit ``verify`` would use now (#426)."""

from __future__ import annotations

import textwrap

import pytest

from testerkit.execution._state import push_in_test, reset_in_test
from testerkit.execution.harness import TestHarness
from testerkit.models.test_config import Limit

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_PART = """
name: Widget
revision: A
characteristics:
  v_part:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP1
    bands:
      - {low: 3.0, high: 3.6}
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pins: [TP2, TP3]
    bands:
      - {nominal: 5.0}
pins:
  TP1: {designator: TP1}
  TP2: {designator: TP2}
  TP3: {designator: TP3}
"""

_STATION = """
name: Bench
instruments:
  dmm: {type: dmm, driver: helpers.Driver}
"""

_FIXTURE = """
name: Jig
connections:
  a: {instrument_role: dmm, uut_pin: TP2}
  b: {instrument_role: dmm, uut_pin: TP3}
"""

_PROFILE = """
steps:
  test_profile:
    limits:
      v: {low: 1.2, high: 1.8, unit: V}
"""

_HELPERS = """
class Driver:
    pass


def missing(context):
    return {}["no such row"]
"""

_TESTS = """
import pytest

from testerkit.execution.harness import TestHarness


def same(limits, context, measurement, name):
    limit = limits[name]
    assert limit == context.limits[name] == limits.get(name) and name in limits
    saved = measurement.limit_low, measurement.limit_high, measurement.limit_nominal
    assert saved == (limit.low, limit.high, limit.nominal)
    assert measurement.unit == limit.unit


@pytest.mark.testerkit_limits(
    v={"low": 1.0, "high": 2.0, "unit": "V"},
    v_tol={"nominal": 5.0, "tolerance_pct": 2, "unit": "V"},
    v_fn={"callable": "Limit(low=1, high=len(list(ctx.limits)) + len(ctx.limits), unit='V')"},
)
def test_written(context, limits, verify):
    same(limits, context, verify("v", 1.5), "v")
    same(limits, context, verify("v_tol", 5.0), "v_tol")
    same(limits, context, verify("v_fn", 2), "v_fn")
    same(limits, context, verify("v_part", 3.3), "v_part")


@pytest.mark.testerkit_limits(v={"low": 1.0, "high": 2.0, "unit": "V"})
def test_profile(context, limits, verify):
    same(limits, context, verify("v", 1.5), "v")
    assert (limits["v"].low, limits["v"].high) == (1.2, 1.8)


@pytest.mark.testerkit_limits(v={"bands": [
    {"when": {"load": 1}, "low": 1, "high": 2},
    {"when": {"load": 2}, "low": 3, "high": 4},
]})
@pytest.mark.testerkit_sweeps([{"load": [1, 2]}])
def test_vectors(context, limits, vectors, verify):
    for vector in vectors:
        same(limits, context, verify("v", vector["load"] * 2 - 0.5), "v")


@pytest.mark.testerkit_characteristics("rail")
@pytest.mark.testerkit_limits(v_conn={"characteristic": "rail", "tolerance_pct": 2})
def test_connections(context, limits, connections, verify):
    for connection in connections:
        same(limits, context, verify("v_conn", 5.0), "v_conn")
    rail = {name: limit for name, limit in limits.items() if limit.characteristic == "rail"}
    assert list(rail) == ["v_conn"]


@pytest.mark.testerkit_limits(v=None)
def test_null(context, limits, verify):
    assert verify("v", 1.5).limit_low is None
    assert limits.get("v") is None and "v" not in limits and context.limits.get("v") is None


@pytest.mark.testerkit_limits(v={"low": 1.0, "high": 2.0, "unit": "V"})
def test_in_a_harness(context, limits, verify):
    harness = TestHarness(limits={"v": {"low": 5, "high": 6}})
    with harness.step():
        for vector in harness.vectors:
            with harness.run_vector(vector):
                assert harness.context.limits["v"] == limits["v"]
                same(limits, context, verify("v", 1.5), "v")


@pytest.mark.testerkit_limits(v={"low": 3.2, "high": 3.4, "unit": "V"})
def test_unit_of_the_call(limits, verify):
    assert verify("v", 3310.0, unit="mV").limit_low == 3200
    assert (limits["v"].low, limits["v"].unit) == (3.2, "V")


@pytest.mark.testerkit_limits(
    v_rail={"low": 3.2, "high": 3.4, "unit": "V"},
    v_key={"callable": "helpers.missing"},
)
def test_the_mapping(context, limits):
    # Listing, counting, comparing and truth run no limit function.
    assert list(limits) == ["v_rail", "v_key"] and len(limits) == 2 and limits
    assert limits == context.limits
    for ask in (limits.get, limits.__getitem__, limits.__contains__):
        with pytest.raises(KeyError, match="no such row"):
            ask("v_key")
    assert 3.3 in limits["v_rail"]
    assert limits.get("nothing") is None and "nothing" not in limits
    with pytest.raises(KeyError, match='Did you mean "v_rail"'):
        limits["v_rial"]
    with pytest.raises(KeyError, match='Did you mean "v_part"'):
        context.limits["v_prt"]


def test_old_names(context):
    with pytest.raises(AttributeError, match="now 'limits': context.limits.get"):
        context.get_limit
    with pytest.raises(AttributeError, match="limit.characteristic == id"):
        context.limits.for_characteristic
    with pytest.raises(AttributeError, match="now 'configure'"):
        context.configure_all
"""


def test_limits_agree_with_verify(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.syspathinsert()
    for folder, name, text in (
        ("parts", "widget", _PART),
        ("stations", "bench", _STATION),
        ("fixtures", "jig", _FIXTURE),
        ("profiles", "p", _PROFILE),
    ):
        (pytester.path / folder).mkdir()
        (pytester.path / folder / f"{name}.yaml").write_text(text)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    pytester.makepyfile(helpers=_HELPERS, test_limits_read=_TESTS)

    result = pytester.runpytest(
        "--test-profile=p",
        "--station-definition=bench",
        "--fixture-definition=jig",
        "--mock-instruments",
        "--uut-serial-number=LM-" + pytester.path.name,
    )

    result.assert_outcomes(passed=9)


def test_in_a_script_a_harness_shows_its_own_limits() -> None:
    token = push_in_test(False)
    try:
        harness = TestHarness(limits={"v": Limit(low=5, high=6)})
        assert harness.context.limits["v"].low == 5
        assert list(harness.context.limits) == ["v"]
    finally:
        reset_in_test(token)
