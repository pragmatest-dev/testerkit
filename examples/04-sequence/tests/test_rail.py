"""Rail tests with no decorators — the sequence next door carries the config.

Compare ``tests/test_rail.py`` (this file) to ``sequences/rail.yaml``.
The sequence declares:

* a sequence-wide ``limits`` entry for ``v_rail``
* a ``sweeps`` entry on ``vin`` for ``rail_holds_across_input``
* a ``limits`` entry for ``i_idle`` on the ``idle_current`` step
* a ``retry`` entry on ``intermittent_glitch`` (the YAML form of the
  ``testerkit_retry`` marker introduced inline in stage 2)

Nothing in this file imports TesterKit. The test function signatures
alone drive execution; config lives in YAML.
"""

from __future__ import annotations


def test_rail_within_spec(verify, psu, dmm) -> None:
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


def test_rail_holds_across_input(verify, psu, dmm, vin: float) -> None:
    psu.set_voltage(vin)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


# Module-level counter — pytest-rerunfailures re-runs the function but
# does not re-import the module, so the counter persists across attempts.
_attempts = [0]


def test_intermittent_glitch(verify, psu, dmm) -> None:
    """First execution raises; the step's ``retry`` catches it."""
    _attempts[0] += 1
    if _attempts[0] == 1:
        raise OSError("simulated VISA timeout")
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


class TestIdle:
    """Group related checks with a class; a step names one as ``TestIdle::test_idle_current``."""

    def test_idle_current(self, verify, psu) -> None:
        verify("i_idle", psu.measure_current())

    def test_no_load_voltage(self, verify, dmm) -> None:
        verify("v_rail", dmm.measure_dc_voltage())
