"""API request/response models."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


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
    test_path: str | None = None  # pytest target — directory or node-id list; none = no path
    sequence: str | None = None  # --sequence (none = default_sequence)
    no_sequence: bool = False  # --no-sequence
    test_profile: str | None = None  # --test-profile
    no_test_profile: bool = False  # --no-test-profile
    test_phase: str | None = None  # --test-phase
    operator_id: str | None = None  # --operator
    mock_instruments: bool | None = None  # true/false: --mock-instruments / --no-...; none: neither
    auto_confirm: bool = False  # --auto-confirm


class RunStatus(BaseModel):
    """Status of a test run."""

    run_id: str
    status: Literal["pending", "running", "completed", "failed"]
    progress_pct: int = 0
    current_step: str | None = None


class ActiveRun(BaseModel):
    """Public summary of one currently-tracked run.

    Returned by ``TestRunner.list_active()``; consumed by the
    ``/api/active`` endpoint and the live UI.
    """

    run_id: str
    status: Literal["pending", "running", "completed", "failed"]
    progress_pct: int = 0
    current_step: str | None = None
    uut_serial_number: str | None = None
    station_definition: str | None = None


class DialogCreate(BaseModel):
    """Request body for creating a dialog."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["confirm", "choice", "input"] = "confirm"
    title: str
    message: str
    run_id: str | None = None
    step_name: str | None = None
    timeout_seconds: float | None = None
    # For choice dialogs
    choices: list[str] | None = None
    allow_multiple: bool = False
    # For input dialogs
    placeholder: str = ""
    default_value: str = ""
    suggestions: list[str] = Field(default_factory=list)
    # For confirm dialogs
    confirm_label: str = "Confirm"
    cancel_label: str = "Cancel"


class DialogRespondRequest(BaseModel):
    """Request body for responding to a dialog."""

    model_config = ConfigDict(extra="forbid")

    confirmed: bool = False
    choice: int | None = None
    choices: list[int] | None = None
    value: str | None = None
    cancelled: bool = False


class SaveRequest(BaseModel):
    """Request body for saving an entity via the unified save endpoint."""

    model_config = ConfigDict(extra="forbid")

    content: dict[str, Any]
    project: str | None = None
