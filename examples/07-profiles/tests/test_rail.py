"""Test bodies shrink further — limits derive from the part spec.

Each test is bound to a characteristic by a marker (``rail_3v3``,
``idle_current``). The body iterates ``context.connections`` so each
measurement row stamps ``characteristic`` / ``spec_ref`` / ``uut_pin``.
Single-pin characteristics iterate once; multi-pin ones iterate
per-pin — same loop shape either way. ``TestIdle`` has two characteristics
in scope, so each test loops over the pins of the one it checks. ``observe`` inside the loop is
pinned the same way — the active connection stamps ``uut_pin`` on the
observation, not just on judged measurements.
"""

from __future__ import annotations

import pytest


@pytest.mark.testerkit_characteristics(["rail_3v3"])
def test_rail_within_spec(verify, observe, psu, context) -> None:
    psu.set_voltage(5.0)
    for connection in context.connections:
        # observe inside the connections loop → uut_pin auto-stamped from the active pin
        observe("rail_current", psu.measure_current(), unit="A")
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("v_rail", reading)


@pytest.mark.testerkit_characteristics(["rail_3v3"])
def test_rail_holds_across_input(verify, psu, context, vin: float) -> None:
    psu.set_voltage(vin)
    for connection in context.connections:
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("v_rail", reading)


@pytest.mark.testerkit_characteristics(["rail_3v3", "idle_current"])
@pytest.mark.testerkit_limits(
    v_rail={"characteristic": "rail_3v3", "tolerance_pct": 2},
    i_idle={"characteristic": "idle_current", "tolerance_pct": 20},
)
class TestIdle:
    def test_idle_current(self, verify, context) -> None:
        for connection in context.connections.for_characteristic("idle_current"):
            reading = connection.instrument.measure_current(connection.instrument_channel)
            verify("i_idle", reading)

    def test_no_load_voltage(self, verify, context) -> None:
        for connection in context.connections.for_characteristic("rail_3v3"):
            reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
            verify("v_rail", reading)
