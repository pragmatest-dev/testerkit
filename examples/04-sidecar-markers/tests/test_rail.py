"""Rail tests with their config as markers.

* a file-wide ``testerkit_limits`` for ``v_rail`` (``pytestmark``)
* a per-test ``testerkit_sweeps`` on ``vin`` for the sweep
* a class-level ``testerkit_limits`` for ``i_idle`` that every method in ``TestIdle`` inherits
* a per-test ``testerkit_retry`` on ``test_intermittent_glitch``
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})


def test_rail_within_spec(verify, psu, dmm) -> None:
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])
def test_rail_holds_across_input(verify, psu, dmm, vin: float) -> None:
    psu.set_voltage(vin)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


# Module-level counter — pytest-rerunfailures re-runs the function but
# does not re-import the module, so the counter persists across attempts.
_attempts = [0]


@pytest.mark.testerkit_retry(max_retries=2, delay=0.05)
def test_intermittent_glitch(verify, psu, dmm) -> None:
    """First execution raises; testerkit_retry catches it."""
    _attempts[0] += 1
    if _attempts[0] == 1:
        raise OSError("simulated VISA timeout")
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


@pytest.mark.testerkit_limits(i_idle={"low": 0.0, "high": 0.1, "unit": "A"})
class TestIdle:
    """Group related checks with a class; share class-level markers."""

    def test_idle_current(self, verify, psu) -> None:
        verify("i_idle", psu.measure_current())

    def test_no_load_voltage(self, verify, dmm) -> None:
        verify("v_rail", dmm.measure_dc_voltage())
