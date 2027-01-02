"""What a step is working with right now, for a debugger to show while the run is paused.

Read only: it reports what the harness already holds and changes nothing.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from testerkit.execution._state import (
    get_active_connection,
    get_active_limits,
    get_active_profile_name,
    get_current_context,
    get_current_step,
    get_current_vector,
    get_instrument_records,
)
from testerkit.models.test_config import FixtureConnection, Limit


class PausedValue(BaseModel):
    """One input or output."""

    name: str
    value: float | int | bool | str | None
    unit: str | None = None


class PausedLimit(BaseModel):
    """One measurement's limit at the step's present inputs."""

    name: str
    limit: Limit | None = None
    # Why there is no limit to show.
    note: str | None = None


class PausedStep(BaseModel):
    """The step a paused run is in."""

    step: str
    section: str | None = None
    vector_index: int | None = None
    step_retry: int = 0
    # Empty outside a vector.
    vector_retry: int | None = None
    inputs: list[PausedValue] = Field(default_factory=list)
    limits: list[PausedLimit] = Field(default_factory=list)
    outputs: list[PausedValue] = Field(default_factory=list)
    connection: FixtureConnection | None = None
    station: str | None = None
    part: str | None = None
    profile: str | None = None
    # Roles whose instrument is a mock.
    mocked: list[str] = Field(default_factory=list)


def _values(values: dict[str, Any], units: dict[str, str]) -> list[PausedValue]:
    return [
        PausedValue(
            name=name,
            value=value if isinstance(value, bool | int | float | str | None) else repr(value),
            unit=units.get(name),
        )
        for name, value in values.items()
    ]


def _limit(context: Any, name: str, config: Any) -> PausedLimit:
    if config.callable or any(band.callable for band in config.bands):
        # The project's own code: looking must not run it.
        return PausedLimit(name=name, note="worked out by code when checked")
    try:
        limit = context.limits.get(name)
    except Exception as exc:  # noqa: BLE001  (a limit that cannot be worked out is shown, not raised)
        return PausedLimit(name=name, note=str(exc))
    return PausedLimit(name=name, limit=limit, note=None if limit else "no limit")


def paused_step() -> PausedStep | None:
    """The step this thread is in, or ``None`` outside a step."""
    step = get_current_step()
    context = get_current_context()
    if step is None or context is None:
        return None
    vector = get_current_vector()
    return PausedStep(
        step=step.name,
        section=step.step_section,
        vector_index=vector.index if vector is not None else None,
        step_retry=step.retry,
        vector_retry=vector.retry if vector is not None else None,
        inputs=_values(context._inputs(), context._configured_units),
        limits=[_limit(context, name, cfg) for name, cfg in get_active_limits().items()],
        outputs=_values(context._outputs(), context._observed_units),
        connection=get_active_connection(),
        station=context.station.id if context.station is not None else None,
        part=context.part.id if context.part is not None else None,
        profile=get_active_profile_name(),
        mocked=sorted(role for role, rec in get_instrument_records().items() if rec.mocked),
    )
