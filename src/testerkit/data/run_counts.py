"""Whether a run counts (Y292): not in ``development``, and not a rehearsal.

The one place that decides it: :func:`counts_sql` in SQL, :func:`run_counts` in Python.
A reader whose caller has chosen the phases (``development`` among them, perhaps) passes no
phase; rehearsals are left out all the same.
"""

from __future__ import annotations

from testerkit.models.project import DEVELOPMENT


def run_counts(test_phase: str | None, run_rehearsal: bool | None) -> bool:
    """Whether a run of *test_phase* with this ``run_rehearsal`` value counts. ``None`` for
    the phase: the phases are already chosen."""
    return test_phase != DEVELOPMENT and not run_rehearsal


def counts_sql(phase_column: str | None, rehearsal_column: str = "run_rehearsal") -> str:
    """The SQL condition for the runs that count. ``None`` for *phase_column*: the phases are
    already chosen."""
    conditions = [_not_rehearsal_sql(rehearsal_column)]
    if phase_column is not None:
        conditions.insert(0, _not_development_sql(phase_column))
    return " AND ".join(conditions)


def _not_rehearsal_sql(column: str) -> str:
    """Empty is a run that is not one."""
    return f"{column} IS NOT TRUE"


def _not_development_sql(column: str) -> str:
    return f"{column} != '{DEVELOPMENT}'"
