"""API request/response models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

from testerkit.data.models import Outcome
from testerkit.execution.inline import check_inline_limits, check_inline_marks
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import SequenceConfig


class InlineSequence(SequenceConfig):
    """A sequence given in the launch: the ``sequences/<id>.yaml`` schema, with no id (it runs
    as ``inline``)."""

    id: SkipJsonSchema[str] = Field("inline", exclude=True)

    @model_validator(mode="before")
    @classmethod
    def _no_id(cls, data: Any) -> Any:
        if isinstance(data, dict) and "id" in data:
            raise ValueError("an inline sequence has no id; it runs as `inline`")
        return data


class LaunchRequest(BaseModel):
    """Request to launch a test run."""

    model_config = ConfigDict(extra="forbid")

    uut_part_number: str | None = None  # --uut-part-number
    uut_revision: str | None = None  # --uut-revision
    uut_serial_number: str | None = None  # --uut-serial
    uut_serial_numbers: dict[str, str] | None = None  # site -> serial; --uut-serials
    uut_lot_number: str | None = None  # --uut-lot-number
    station_definition: str | None = None  # --station
    station_serial_number: str | None = None  # --station-serial
    fixture_definition: str | None = None  # --fixture
    fixture_serial_number: str | None = None  # --fixture-serial
    site: str | None = None  # index or name; --site
    # pytest target(s): a directory, file or node id, or a list of them; none = no path
    test_path: str | list[str] | None = None
    keyword: str | None = None  # pytest -k expression, one argument
    sequence: str | None = None  # --sequence (none = default_sequence)
    no_sequence: bool = False  # --no-sequence
    test_profile: str | None = None  # --test-profile
    no_test_profile: bool = False  # --no-test-profile
    test_phase: str | None = None  # --test-phase
    rehearse: bool = False  # --rehearse
    operator_id: str | None = None  # --operator
    mock_instruments: bool | None = None  # true/false: --mock-instruments / --no-...; none: neither
    auto_confirm: bool = False  # --auto-confirm
    # Who is launching, as the caller declares it (not stored). An `agent` launch with real
    # instruments is refused auto-confirm from every source (E5).
    started_by: Literal["operator", "agent"] = "operator"
    # E1: a sequence and/or profile given inline (the sequence and profile file schemas); each
    # excludes the named field of its kind. Written as run-scoped files, never into the project.
    inline_sequence: InlineSequence | None = None
    inline_profile: ProfileConfig | None = None
    # input name -> value for the project's `required_inputs:`; each is the value of the
    # CLI's per-input flag (`--<name>`). A value given here is not asked.
    inputs: dict[str, str] | None = None

    @model_validator(mode="after")
    def _inline_excludes_named(self) -> LaunchRequest:
        if self.inline_sequence is not None and (self.sequence or self.no_sequence):
            raise ValueError(
                "`inline_sequence` cannot be combined with `sequence` or `no_sequence`"
            )
        if self.inline_profile is not None and (self.test_profile or self.no_test_profile):
            raise ValueError(
                "`inline_profile` cannot be combined with `test_profile` or `no_test_profile`"
            )
        check_inline_marks(self.inline_sequence, self.inline_profile)
        check_inline_limits(self.inline_sequence, self.inline_profile)
        return self


class RunStatus(BaseModel):
    """Where a run stands, for any run in the project however it was started.

    The run's own record, as the runs table keeps it: ``outcome`` (empty while it runs),
    ``message``, ``started_at``, ``ended_at`` and ``sequence_id`` (the sequence the run
    follows, however it was chosen; empty on a plain run). ``status`` is only a convenience derived
    from them: ``pending`` (launched, nothing recorded yet), ``running`` or ``ended``. A
    failing unit under test is an ended run with outcome ``failed``; a run that could not
    finish is ended with outcome ``errored`` and a message.
    """

    run_id: str
    status: Literal["pending", "running", "ended"]
    outcome: Outcome | None = None
    message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    progress_pct: int = 0
    current_step: str | None = None
    sequence_id: str | None = None


class ActiveRun(RunStatus):
    """Public summary of one tracked run: its ``RunStatus`` (one vocabulary for a run
    everywhere, read from the run's own record) with the unit and station it was launched for.

    Returned by ``TestRunner.list_active()``; consumed by the ``/api/active`` endpoint and
    the live UI.
    """

    uut_serial_number: str | None = None
    station_definition: str | None = None


class DialogRespondRequest(BaseModel):
    """Request body for responding to a dialog."""

    model_config = ConfigDict(extra="forbid")

    confirmed: bool = False
    choice: int | None = None
    value: str | None = None
    cancelled: bool = False
    # Who answered: `operator` (a person, or an agent relaying the person's answer) or
    # `agent` (the agent's own answer; the run takes it only when it allows one, Y218 (83), (86)).
    answered_by: Literal["operator", "agent"] = "operator"


class NewRequest(BaseModel):
    """Request body for creating an entity from a template via ``POST /new/{entity_type}``."""

    model_config = ConfigDict(extra="forbid")

    template: str
    id: str | None = None
    project: str | None = None


class SaveRequest(BaseModel):
    """Request body for saving an entity via the unified save endpoint."""

    model_config = ConfigDict(extra="forbid")

    content: dict[str, Any]
    project: str | None = None
    version: str | None = None
    preview: bool = False
