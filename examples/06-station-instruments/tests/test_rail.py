"""Bench is config-driven now — instruments come from the station YAML
and pin↔channel routing comes from the fixture YAML. Tests iterate
``ctx.connections`` instead of naming an instrument explicitly per
measurement.

Two new step fields also land here (both in ``sequences/rail.yaml``):

* ``mocks`` — patch one or more methods on a fixture for one step.
  Use case: the station's ``mock_config`` returns a nominal
  value; to exercise a fault path (OVP, undervoltage) you need a
  *different* return for one step.
* ``prompts`` — gate the step on operator interaction (a
  confirmation, a choice, an input). ``TESTERKIT_USE_AUTO_ANSWERS=1``
  drives the demo without a tty; production runs route through a
  UI handler or terminal.

One test keeps all three markers inline (``testerkit_characteristics``,
``testerkit_connections``, ``testerkit_limits``): a step that states none
of those fields uses the markers its test carries.

The conftest from earlier stages is gone — instrument fixtures
(``psu``, ``dmm``) are auto-registered from
``stations/bench_01.yaml``. Limits flow from the part spec
introduced in stage 5; the fixture YAML wires UUT pins through the
station instruments.
"""

from __future__ import annotations

import pytest


def test_rail_within_spec(verify, psu, dmm, context) -> None:
    """5 V in → 3.3 V out; iterate the rail_3v3 fixture connection."""
    psu.set_voltage(5.0)
    psu.set_current(0.5)
    for _ in context.connections:
        verify("v_rail", dmm.measure_dc_voltage())


def test_rail_holds_across_input(verify, psu, dmm, context, vin: float) -> None:
    """Sweep vin; same connection iteration, same spec-driven limit."""
    psu.set_voltage(vin)
    for _ in context.connections:
        verify("v_rail", dmm.measure_dc_voltage())


@pytest.mark.testerkit_characteristics("rail_3v3")
@pytest.mark.testerkit_connections(["vout_measure"])
@pytest.mark.testerkit_limits(v_rail={"characteristic": "rail_3v3", "tolerance_pct": 2})
def test_rail_inline_markers(verify, psu, dmm, connections) -> None:
    """All three markers inline. ``connections`` fixture (sibling to
    ``context.connections``) drives iteration."""
    psu.set_voltage(5.0)
    for _ in connections:
        verify("v_rail", dmm.measure_dc_voltage())


def test_ovp_path(verify, psu, dmm) -> None:
    """The step's ``mocks`` override the bench mock so the OVP band sees a real OVP value.

    Without the override, ``dmm.measure_dc_voltage()`` returns 3.31
    (from ``stations/bench_01.yaml: mock_config:``) which falls below
    the ``v_overvoltage`` band (4.0-5.0) and the step fails.
    """
    psu.set_voltage(5.0)
    verify("v_overvoltage", dmm.measure_dc_voltage())


def test_operator_choice(measure, prompt, psu, dmm) -> None:
    """With auto answers on, the step's auto answer is given; the assert proves the prompt fired.

    No limit is configured for this gate — the rail value is recorded as
    DONE via ``measure``. ``verify`` is for judgment-bearing
    measurements; ``measure`` is the recorder.
    """
    chosen = prompt("pick_fixture")
    assert chosen == "bench_01"
    psu.set_voltage(5.0)
    measure("v_rail", dmm.measure_dc_voltage())


class TestIdle:
    def test_idle_current(self, verify, psu, context) -> None:
        for _ in context.connections:
            verify("i_idle", psu.measure_current())

    def test_no_load_voltage(self, verify, dmm, context) -> None:
        for _ in context.connections:
            verify("v_rail", dmm.measure_dc_voltage())
