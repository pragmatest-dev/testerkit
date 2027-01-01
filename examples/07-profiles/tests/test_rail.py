"""Test bodies shrink further — limits derive from the part spec.

Each measurement is named after what it measures (``rail_3v3``,
``idle_current``), so a tolerance under that name is all a limit states. Each
loop says which characteristic's pins it visits with
``connections.for_characteristic(...)``, so each measurement row stamps
``characteristic`` / ``spec_ref`` / ``uut_pin``. Single-pin characteristics
iterate once; multi-pin ones iterate per pin — same loop shape either way.
``observe`` inside the loop is pinned the same way — the active connection
stamps ``uut_pin`` on the observation, not just on judged measurements.
"""

from __future__ import annotations

import pytest


def test_rail_within_spec(verify, observe, stream, psu, connections) -> None:
    psu.set_voltage(5.0)
    for connection in connections.for_characteristic("rail_3v3"):
        # observe inside the connections loop → uut_pin auto-stamped from the active pin
        observe("rail_current", psu.measure_current(), unit="A")
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        stream("dmm.dc_voltage", reading)  # a channel to watch; a driver call saves nothing
        verify("rail_3v3", reading)


def test_rail_holds_across_input(verify, stream, psu, connections, vin: float) -> None:
    psu.set_voltage(vin)
    for connection in connections.for_characteristic("rail_3v3"):
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        stream("dmm.dc_voltage", reading)
        verify("rail_3v3", reading)


@pytest.mark.testerkit_limits(rail_3v3={"tolerance_pct": 2}, idle_current={"tolerance_pct": 20})
class TestIdle:
    def test_idle_current(self, verify, connections) -> None:
        for connection in connections.for_characteristic("idle_current"):
            reading = connection.instrument.measure_current(connection.instrument_channel)
            verify("idle_current", reading)

    def test_no_load_voltage(self, verify, connections) -> None:
        for connection in connections.for_characteristic("rail_3v3"):
            reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
            verify("rail_3v3", reading)
