"""How a measurement's numbers, limit and test conditions read in text.

Shared by ``testerkit show`` and the failure diagnosis, so both say the same thing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from testerkit.data._json_numbers import nested_text
from testerkit.data.step_names import target_file

# How a measurement's limit reads, by comparator. Any other (or none) is an inclusive range.
_LIMIT_TEXT = {
    "EQ": "== {nominal}",
    "NE": "!= {nominal}",
    "LT": "< {high}",
    "LE": "<= {high}",
    "GT": "> {low}",
    "GE": ">= {low}",
    "GELT": ">= {low} and < {high}",
    "GTLE": "> {low} and <= {high}",
    "GTLT": "> {low} and < {high}",
}


def mock_roles(instruments: Sequence[Mapping[str, Any]]) -> tuple[list[str], frozenset[str]]:
    """The mocks the run used, from its instrument records: all of them, and the ones to name
    again at a measurement. A role the run only declares, and never connected, is left out.
    When every instrument the run used is a mock, naming them once for the run is enough."""
    used = [i for i in instruments if i.get("connected")]
    mocks = sorted({str(i["role"]) for i in used if i.get("mocked")})
    every = all(i.get("mocked") for i in used)
    return mocks, frozenset() if every else frozenset(mocks)


def mock_note(role: str | None, named: frozenset[str]) -> str:
    """``(mock: dmm)`` for a measurement whose instrument is one of the *named* mocks."""
    return f"(mock: {role})" if role in named else ""


def number_text(value: Any) -> str:
    """A reading or bound without floating-point tails (0.198, not 0.19799999999999998)."""
    if isinstance(value, float):
        return f"{value:.9g}"
    if isinstance(value, list | dict):
        return nested_text(value)
    return "—" if value is None else str(value)


def values_text(values: dict[str, Any]) -> str:
    """Named values on one line: ``temp=24.5, firmware=1.4.2``."""
    return ", ".join(f"{name}={number_text(value)}" for name, value in values.items())


def bound_value(value: float | None) -> float | None:
    """A limit bound for an exported file: 3.4485, not 3.4484999999999997.

    15 significant digits is what a double holds, so no stated value is lost.
    """
    return None if value is None else float(f"{value:.15g}")


def limit_text(
    low: float | None = None,
    high: float | None = None,
    nominal: float | None = None,
    comparator: str | None = None,
) -> str:
    """The limit a measurement was judged against, or ``""`` when it had none."""
    comparator = comparator or ""
    if comparator in ("EQ", "NE"):
        if nominal is None:
            return ""
    elif low is None and high is None:
        return ""
    template = _LIMIT_TEXT.get(comparator)
    if template is None:
        template = "<= {high}" if low is None else ">= {low}" if high is None else "{low} to {high}"
    return template.format(
        low=number_text(low), high=number_text(high), nominal=number_text(nominal)
    )


def conditions_text(inputs: Mapping[str, Any]) -> str:
    """The input values a measurement was taken at (``load_current=0.15``), by name: a store
    gives them back in no fixed order. Stored files and channel recordings are left out."""
    texts = ((name, value, number_text(value)) for name, value in sorted(inputs.items()))
    return ", ".join(
        f"{name}={text}"
        for name, value, text in texts
        if not (isinstance(value, str | list | dict) and "://" in text)
    )


def _step_of(row: Any) -> tuple[Any, ...]:
    return (row.run_id, row.step_path, row.step_target, row.vector_outer_index)


def last_attempts(steps: Sequence[Any]) -> list[Any]:
    """One record for each step: a retried step has a record for each attempt, and its last
    one counts."""
    return list({_step_of(s): s for s in sorted(steps, key=lambda s: s.step_retry or 0)}.values())


def step_status(step: Any, *, run_ended: bool) -> str:
    """What a step record says of its step: ``running`` until it ends, then its outcome, or
    ``not_started``. A step without an end in a run that has one was cut off: ``aborted``, which
    0.7 did not save on the step."""
    if step.started_at and not step.ended_at and step.outcome != "aborted":
        return (step.outcome or "aborted") if run_ended else "running"
    return step.outcome or "not_started"


def shown_reason(message: str, status: str) -> str:
    """The message as shown under a step or vector of this status. Under ``not_started`` the
    status already says what the saved message starts with."""
    return message.removeprefix("not started: ") if status == "not_started" else message


def not_started_vectors(step: Any, steps: Sequence[Any], vectors: Sequence[Any]) -> list[Any]:
    """The vectors of one step record that did not start, given under the step's last attempt."""
    unrun = [v for v in vectors if v.started_at is None and _step_of(v) == _step_of(step)]
    if not unrun:
        return []
    own = [s for s in steps if _step_of(s) == _step_of(step)]
    return unrun if last_attempts(own)[0] is step else []


def observed_lines(step: Any, steps: list[Any], vectors: list[Any]) -> list[str]:
    """What one step record observed, one line per vector (with its conditions).

    *steps* and *vectors* are the step and vector rows of the run. A step's row repeats what
    its latest vector observed, and a class's or called sequence's what its tests observed: each
    value is printed once, with the vector or the test that has it.
    """

    def record(row: Any) -> tuple[Any, ...]:
        return (
            row.step_path,
            row.step_target,
            row.step_retry,
            row.step_index,
            row.vector_outer_index,
        )

    def told(rows: list[Any]) -> set[tuple[str, str]]:
        return {(n, repr(v)) for row in rows for n, v in (row.outputs or {}).items()}

    inside = f"{step.step_path}/"
    # Of two classes of one name in different files, only this one's tests.
    file = target_file(step.step_target)
    below = told(
        [
            r
            for r in [*steps, *vectors]
            if (r.step_path or "").startswith(inside)
            and (not file or target_file(r.step_target) in ("", file))
        ]
    )

    def lines_of(outputs: dict[str, Any], shown: set[tuple[str, str]]) -> str:
        return values_text({n: v for n, v in outputs.items() if (n, repr(v)) not in shown})

    own = [v for v in vectors if v.outputs and record(v) == record(step)]
    rest = lines_of(step.outputs or {}, below | told(own))
    lines = [rest] if rest else []
    for vector in own:
        if values := lines_of(vector.outputs, below):
            at = conditions_text(vector.inputs or {})
            lines.append(values + (f" at {at}" if at else ""))
    return lines


def statistic_text(value: float | None, decimals: int) -> str:
    """A mean or sigma with ``decimals`` decimals, or in significant digits when those
    would show it as zero."""
    value = value or 0.0
    if value == 0 or abs(value) >= 10.0 ** (1 - decimals):
        return f"{value:.{decimals}f}"
    return f"{value:.3g}"
