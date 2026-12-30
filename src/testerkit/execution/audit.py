"""Runner-neutral traceability audit (the ``require_characteristics`` requirement).

Walks the just-completed step's measurements and reports any that name no
``characteristic``. Works for any runner that records measurements
through :class:`RunScope` — pytest, OpenHTF, unittest wrappers all share this check.
"""

from __future__ import annotations

from typing import Any

from testerkit.execution.phase_policy import RequirementInForce


def audit_traceability(
    logger_inst: Any, *, requirement: RequirementInForce | None, spec_active: bool
) -> None:
    """Check the current step's measurements are linked to the part.

    Nothing is checked unless the stamped phase requires ``require_characteristics``
    (*requirement* is its in-force entry) and a part is in use (*spec_active*). Then every
    measurement of the just-completed step, step-level or in a vector, must name a
    ``characteristic`` (a pin alone is not enough, Y386); otherwise
    :class:`AssertionError` is raised so the test fails, naming the measurements, the policy and
    where it was turned on.
    """
    if requirement is None or not spec_active:
        return
    steps = getattr(getattr(logger_inst, "test_run", None), "steps", None)
    if not steps:
        return
    step = steps[-1]

    measurements = [*step.measurements, *(m for vec in step.vectors for m in vec.measurements)]
    unlinked = sorted({m.name for m in measurements if not m.characteristic})
    if unlinked:
        raise AssertionError(
            f"{requirement.describe()}: "
            f"{', '.join(repr(name) for name in unlinked)} "
            f"name{'s' if len(unlinked) == 1 else ''} no characteristic.\n"
            "  Fix: name the characteristic of the part that each reading proves (a limit with "
            "`characteristic:`, or `testerkit_characteristics` on the test), or set "
            "`require_characteristics: false` under the phase in testerkit.yaml"
        )
