"""Runner-neutral traceability audit (the ``measurements_linked_to_spec`` requirement).

Walks the just-completed step's measurements and reports any that name neither a
``characteristic`` nor a ``uut_pin``. Works for any runner that records measurements
through :class:`RunScope` — pytest, OpenHTF, unittest wrappers all share this check.
"""

from __future__ import annotations

from typing import Any

from testerkit.execution.phase_policy import RequirementInForce


def audit_traceability(
    logger_inst: Any, *, requirement: RequirementInForce | None, spec_active: bool
) -> None:
    """Check the current step's measurements are linked to the part.

    Nothing is checked unless the stamped phase requires ``measurements_linked_to_spec``
    (*requirement* is its in-force entry) and a part is in use (*spec_active*). Then every
    measurement of the just-completed step, step-level or in a vector, must name a
    ``characteristic`` or a ``uut_pin``; otherwise :class:`AssertionError` is raised so
    the test fails, naming the measurements, the requirement and where it was turned on.
    """
    if requirement is None or not spec_active:
        return
    steps = getattr(getattr(logger_inst, "test_run", None), "steps", None)
    if not steps:
        return
    step = steps[-1]

    measurements = [*step.measurements, *(m for vec in step.vectors for m in vec.measurements)]
    unlinked = sorted({m.name for m in measurements if not m.characteristic and not m.uut_pin})
    if unlinked:
        raise AssertionError(
            f"{requirement.describe()}: "
            f"{', '.join(repr(name) for name in unlinked)} name neither a characteristic nor a "
            "uut_pin.\n  Fix: link each measurement to the part (a limit with `characteristic:`, "
            "or a measurement on a connection's pin), or take `measurements_linked_to_spec` "
            "out of the phase's `require:` list in testerkit.yaml"
        )
