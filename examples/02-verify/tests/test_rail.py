"""Same tests, but measurements now flow into a Parquet log.

The TesterKit pytest plugin provides the ``verify`` fixture. Every call
to ``verify(name, value, limit=...)`` writes a row with the name,
value, unit, limit, and pass/fail outcome — so you get the ``value``
persisted, not just a pass/fail.

Test vectors are introduced here too: ``@pytest.mark.testerkit_sweeps``
is the runner-neutral name for declaring sweep axes. Each kwarg is
one axis; multiple kwargs cross-product — same family shape as
``testerkit_limits``. Limits are still inline in Python here
(``limit={"low": ..., "high": ..., "unit": ...}``); later stages
move them to YAML.

``testerkit_retry`` lands here too. Real benches misbehave — VISA
timeouts, instrument-not-ready blips, thermal-soak races. The
marker declares a retry budget so a single transient failure
doesn't kill the run. Pytest-rerunfailures owns the rerun loop;
``testerkit_retry`` is the runner-neutral handle.
"""

from __future__ import annotations

import pytest

V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail_within_spec(verify, psu, dmm) -> None:
    """Source 5 V into the rail input and log the output voltage."""
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)


@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])
def test_rail_holds_across_input(verify, psu, dmm, vin: float) -> None:
    """Sweep input voltage; every reading becomes its own row in the log."""
    psu.set_voltage(vin)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)


# Module-level counter — pytest-rerunfailures re-runs the function but
# does not re-import the module, so the counter persists across attempts.
_attempts = [0]


@pytest.mark.testerkit_retry(max_retries=2, delay_seconds=0.05)
def test_intermittent_glitch(verify, psu, dmm) -> None:
    """First execution raises; retry catches it; the retry passes.

    ``pytest -v`` shows ``RERUN`` followed by ``PASSED``. Drop the
    marker and the same test errors out on the original execution.
    """
    _attempts[0] += 1
    if _attempts[0] == 1:
        raise OSError("simulated VISA timeout")
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
