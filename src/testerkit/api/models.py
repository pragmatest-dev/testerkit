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

    @model_validator(mode="before")
    @classmethod
    def _renamed(cls, data: Any) -> Any:
        if isinstance(data, dict) and "auto_confirm" in data:
            raise ValueError("`auto_confirm` is now `use_auto_answers`")
        return data

    uut_part_number: str | None = Field(default=None, description="Part number of the unit.")
    uut_revision: str | None = Field(default=None, description="Revision of the unit.")
    uut_serial_number: str | None = Field(default=None, description="Serial number of the unit.")
    uut_serial_numbers: dict[str, str] | None = Field(
        default=None,
        description=(
            "Serial numbers of the units in a run with several sites, by the name of the site."
        ),
    )
    uut_lot_number: str | None = Field(default=None, description="Lot number of the unit.")
    station_definition: str | None = Field(
        default=None,
        description="Station that the run uses: its file name in `stations/` without `.yaml`.",
    )
    station_serial_number: str | None = Field(
        default=None, description="Serial number of the station, in place of its file name."
    )
    fixture_definition: str | None = Field(
        default=None,
        description="Fixture that the run uses: its file name in `fixtures/` without `.yaml`.",
    )
    fixture_serial_number: str | None = Field(
        default=None, description="Serial number of the fixture."
    )
    site: str | None = Field(
        default=None, description="Only this site, by its number from 0 or its name."
    )
    test_path: str | list[str] | None = Field(
        default=None,
        description=(
            "What runs: a folder, a file or a test such as "
            "`tests/test_rail.py::test_rail`, or a list of them; with a sequence, only "
            "its steps that run these tests."
        ),
    )
    keyword: str | None = Field(
        default=None,
        description=(
            "Only tests whose name fits this `pytest` expression, as with the option `-k`."
        ),
    )
    sequence: str | None = Field(
        default=None,
        description=(
            "Sequence that runs: its file name in `sequences/` without `.yaml`; left out, "
            "the project's `default_sequence`."
        ),
    )
    no_sequence: bool = Field(
        default=False,
        description=(
            "`true` runs without a sequence, also when the project has a `default_sequence`."
        ),
    )
    test_profile: str | None = Field(
        default=None,
        description="Profile that the run uses: its file name in `profiles/` without `.yaml`.",
    )
    no_test_profile: bool = Field(
        default=False,
        description=(
            "`true` runs without a profile, also when the project has a `default_profile`."
        ),
    )
    test_phase: str | None = Field(
        default=None, description="Phase of the run, such as `production`."
    )
    rehearse: bool = Field(
        default=False,
        description=(
            "`true` asks for all that the phase asks for, and saves the run as a rehearsal, "
            "which does not count."
        ),
    )
    operator_id: str | None = Field(
        default=None, description="Who runs the test, such as a login name or badge number."
    )
    mock_instruments: bool | None = Field(
        default=None,
        description=(
            "`true` runs with mocks in place of the instruments, `false` with real ones; "
            "left out, the profile or the project decides."
        ),
    )
    use_auto_answers: bool = Field(
        default=False,
        description=(
            "`true` gives the auto answers, so nothing is asked; an AI agent may use it only "
            "with mocks."
        ),
    )
    started_by: Literal["operator", "agent"] = Field(
        default="operator",
        description="Who starts the run: `operator` for a person, `agent` for an AI agent.",
    )
    # E1: a sequence and/or profile given inline (the sequence and profile file schemas); each
    # excludes the named field of its kind. Written as run-scoped files, never into the project.
    inline_sequence: InlineSequence | None = Field(
        default=None,
        description=(
            "Whole sequence that is given here in place of a file; it can't be combined "
            "with `sequence` or `no_sequence`."
        ),
    )
    inline_profile: ProfileConfig | None = Field(
        default=None,
        description=(
            "Whole profile that is given here in place of a file; it can't be combined "
            "with `test_profile` or `no_test_profile`."
        ),
    )
    inputs: dict[str, str] | None = Field(
        default=None,
        description="Answers to the project's `required_inputs`, by name; these are not asked.",
    )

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


class PromptAnswerRequest(BaseModel):
    """Request body for answering a prompt."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _renamed(cls, data: Any) -> Any:
        if isinstance(data, dict) and "cancelled" in data:
            raise ValueError("`cancelled` is now `stopped`")
        return data

    confirmed: bool = Field(default=False, description="`true` to continue, for a confirm prompt.")
    choice: int | None = Field(
        default=None, description="Position of the chosen answer in `choices`, counted from 0."
    )
    value: str | None = Field(default=None, description="Text or number that was entered.")
    stopped: bool = Field(default=False, description="`true` stops the run.")
    answered_by: Literal["operator", "agent"] = Field(
        default="operator",
        description=(
            "Who chose the answer: `operator`, also when an AI agent passes on a person's "
            "answer, or `agent` for an agent's own answer, which is accepted only with "
            "mocks."
        ),
    )


class NewRequest(BaseModel):
    """Request body for creating an entity from a template via ``POST /new/{entity_type}``."""

    model_config = ConfigDict(extra="forbid")

    template: str = Field(description="Shipped definition that is copied, such as `generic_dmm`.")
    id: str | None = Field(
        default=None,
        description=(
            "File name of the new definition without `.yaml`; left out, the name of the template."
        ),
    )
    project: str | None = Field(
        default=None,
        description=(
            "Folder of the project; only the one that the server was started in is "
            "accepted, so it can be left out."
        ),
    )


class SaveRequest(BaseModel):
    """Request body for saving an entity via the unified save endpoint."""

    model_config = ConfigDict(extra="forbid")

    content: dict[str, Any] = Field(
        description=(
            "Keys to change with their new values; a key that is left out stays, `null` "
            "removes one."
        )
    )
    project: str | None = Field(
        default=None,
        description=(
            "Folder of the project; only the one that the server was started in is "
            "accepted, so it can be left out."
        ),
    )
    version: str | None = Field(
        default=None,
        description=(
            "Version that reading the file gave; required to change an existing file, so "
            "that nobody else's change is lost."
        ),
    )
    preview: bool = Field(
        default=False, description="`true` returns the difference and saves nothing."
    )
