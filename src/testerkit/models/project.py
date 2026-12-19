"""Project-level configuration types.

Schema for ``testerkit.yaml`` project config files — flat, all fields at root.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from testerkit.config_errors import ConfigError, did_you_mean
from testerkit.models.data_options import ChannelOptions, FileOptions, SessionOptions, StreamTuning
from testerkit.models.names_and_units import (
    ConditionName,
    Unit,
    get_names_and_units,
    merge_names_and_units,
)
from testerkit.models.sequence import (
    SequenceLimit,
    SkipValue,
    TimeoutSeconds,
    check_marks,
    reject_propagate,
    reject_timeout_key,
)
from testerkit.models.test_config import (
    MockEntry,
    PromptConfig,
    RetryConfig,
    SequenceSweepEntry,
    check_stations_key,
)

_PROFILE_RETIRED_KEYS: dict[str, str] = {
    "facets": "set `test_phase:`; a profile is picked by name (--test-profile or default_profile)",
    "extends": "put the shared part in the sequence, and name that sequence with `sequence:`",
    "phase": "use `test_phase:`",
    "tests": "use `steps:` (one entry per step path of the profile's sequence)",
    "sequences": "use `sequence:` (a profile names one sequence)",
    "station_type": "use `stations:` (a list of station definition names)",
    "verify_requires_limit": "use `phases.<phase>.require` in testerkit.yaml",
    "runner": "put pytest options in pytest.ini or pyproject.toml, and marks in a step's `marks:`",
    "markexpr": "pass -m on the command line; a profile does not select tests",
    "keyword": "pass -k on the command line; a profile does not select tests",
    "addopts": (
        "project-wide options go in pytest.ini or pyproject.toml [tool.pytest.ini_options] "
        "addopts; per-run options (-m, -k, -n, -x, --junitxml) go on the command line"
    ),
    "timeout": (
        "use `timeout_seconds:` (a positive number of seconds), at the top of the profile "
        "or in a step's `steps:` entry"
    ),
}


def _check_step_fields(data: Any, step: str) -> None:
    """A ``steps:`` entry never names, retargets or adds a step."""
    if not isinstance(data, dict):
        return
    for key in ("name", "test", "sequence"):
        if key in data:
            raise ConfigError(
                field=f"steps.{step}.{key}",
                problem=f"a profile cannot change a step's `{key}:`",
                fix="a profile overrides a step's settings; it cannot add, rename or retarget one",
            )


class ProfileStep(BaseModel):
    """One ``steps:`` entry of a profile: overrides for the step at one path.

    Every field is optional and applies only when written. Which fields the step
    accepts depends on the step's kind (test, call or prompt); the check against the
    profile's sequence names the step and the field.
    """

    model_config = ConfigDict(extra="forbid")

    limits: dict[str, SequenceLimit | None] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    sweeps: list[SequenceSweepEntry] = Field(default_factory=list)
    mocks: list[MockEntry] = Field(default_factory=list)
    retry: RetryConfig | None = None
    prompts: dict[str, PromptConfig | None] = Field(default_factory=dict)
    characteristics: list[str] = Field(default_factory=list)
    connections: list[str] | dict[str, Any] | None = None
    requires: list[str] = Field(default_factory=list)
    roles: dict[str, str] = Field(default_factory=dict)
    description: str | None = None
    auto_answers: dict[str, Any] = Field(default_factory=dict)
    marks: list[dict[str, Any]] = Field(default_factory=list)
    on_fail: Literal["continue", "stop"] | None = None
    on_error: Literal["continue", "stop"] | None = None
    timeout_seconds: TimeoutSeconds = None
    # true or "<reason>" skips the step; false un-skips one a lower layer skips (Y218 (60)).
    skip: SkipValue = None
    # A prompt step's dialog, replaced whole; and its CI stand-in answer.
    prompt: PromptConfig | None = None
    auto_answer: Any = None

    @model_validator(mode="before")
    @classmethod
    def _check_propagate(cls, data: Any) -> Any:
        reject_propagate(data)
        reject_timeout_key(data)
        return data

    @field_validator("marks", mode="before")
    @classmethod
    def _check_marks(cls, marks: Any) -> Any:
        return check_marks(marks)


class ProfileConfig(BaseModel):
    """A profile: one flat file that picks a run's phase, fixture and sequence and overrides
    the sequence's steps by path.

    ``sequence`` names the sequence a run of the profile runs; ``params`` set that
    sequence's interface defaults and ``roles`` map its role names to the station's
    (both need ``sequence``). ``steps`` is keyed by step path: ``name``, or
    ``call/child`` inside a call. A profile without ``sequence`` may still carry ``steps``
    for the plain run's tests (a test name, ``Class/method`` or a pytest node id).
    """

    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    test_phase: str | None = None
    sequence: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    roles: dict[str, str] = Field(default_factory=dict)
    steps: dict[str, ProfileStep] = Field(default_factory=dict)
    # Station definitions this profile runs on. A check, not a selector: the
    # chosen station (or a definition it builds on with ``base:``) must be
    # listed. Omitted = any station; an empty list is a load error.
    stations: list[str] | None = None
    # Bind a fixture by id. Resolution chain: ``--fixture`` → this
    # field → ``ProjectConfig.default_fixture``. CLI wins; explicit
    # beats declarative.
    fixture: str | None = None
    mock_instruments: bool | None = None
    auto_confirm: bool | None = None
    # The run's default for a step with no ``on_fail`` / ``on_error`` / ``timeout_seconds`` of
    # its own.
    on_fail: Literal["continue", "stop"] | None = None
    on_error: Literal["continue", "stop"] | None = None
    timeout_seconds: TimeoutSeconds = None

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for old, new in _PROFILE_RETIRED_KEYS.items():
            if old in data:
                raise ConfigError(field=old, problem=f"`{old}` is no longer a profile key", fix=new)
        reject_timeout_key(data)
        check_stations_key(data, old_key="station_type")
        steps = data.get("steps")
        if isinstance(steps, dict):
            for key, entry in steps.items():
                _check_step_fields(entry, str(key))
        return data

    @model_validator(mode="after")
    def _check_needs_sequence(self) -> ProfileConfig:
        if self.sequence is None:
            for key in ("params", "roles"):
                if getattr(self, key):
                    raise ConfigError(
                        field=key,
                        problem=f"`{key}:` is for a sequence, and this profile names none",
                        fix="add `sequence: <id>`, or remove the key",
                    )
        return self


class ProfileEntry(BaseModel):
    """A profile with its name, as listed by the browsing scan."""

    id: str
    config: ProfileConfig


class MultiSiteConfig(BaseModel):
    """Multi-site orchestration knobs.

    Surfaced as ``multi_site:`` in ``testerkit.yaml``; consumed by the
    orchestrator path that spawns one pytest child per site.
    """

    model_config = {"extra": "forbid"}

    # Per-child grace budget after SIGTERM before the orchestrator
    # escalates to SIGKILL. Covers each child's full cleanup chain
    # (``pytest_keyboard_interrupt`` → fixture teardowns →
    # parquet flush). Bump for shops with slow instrument disconnects
    # (e.g. PyVISA timeouts on legacy GPIB hardware).
    child_grace_seconds: float = 5.0


Requirement = Literal[
    "unit_serial_recorded",
    "fixture_serial_recorded",
    "instruments_in_calibration",
    "measurements_linked_to_spec",
    "verify_limit_configured",
    "required_inputs_recorded",
    "bands_covered",
]

_RETIRED_PHASE_KEYS = ("calibration", "limits", "traceability", "guardband_pct", "tur_min")


class PhasePolicy(BaseModel):
    """What a run of one phase requires: ``phases.<phase>.require`` in ``testerkit.yaml``.

    A written list replaces the built-in list for that phase.
    """

    model_config = ConfigDict(extra="forbid")

    require: list[Requirement] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for key in _RETIRED_PHASE_KEYS:
            if key in data:
                raise ConfigError(
                    field=key,
                    problem=f"`{key}:` is no longer a phase key",
                    fix="list what the phase requires: `require: [<requirement>, ...]`",
                )
        return data

    @field_validator("require", mode="before")
    @classmethod
    def _check_names(cls, names: Any) -> Any:
        if not isinstance(names, list):
            return names
        known = get_args(Requirement)
        for index, name in enumerate(names):
            if name not in known:
                hint = did_you_mean(str(name), known)
                raise ConfigError(
                    field=f"require[{index}]",
                    problem=f"unknown requirement {name!r}",
                    fix=(f"did you mean {hint!r}? " if hint else "")
                    + f"choose from: {', '.join(known)}",
                )
        return names


class ServerConfig(BaseModel):
    """TesterKit cloud server connection settings — ``server:`` in ``testerkit.yaml``.

    Consulted by ``testerkit connect`` / ``testerkit forward`` for URL
    resolution (``--url`` → ``$TESTERKIT_SERVER_URL`` → this field → the global
    config written by a prior ``testerkit connect``). The machine's auth
    token never lives here — it is issued by the device-authorization flow
    and stored only in the global credential store, never in a project file.
    """

    model_config = {"extra": "forbid"}

    url: str | None = None


# Keys `required_inputs:` may not declare (Y202, Y218 (41)): every run column and every
# built-in TesterKit flag in key form, minus the two it may fill (Y180). Each maps to the
# flag and environment variable that set it, where they exist. A test keeps this in step
# with RUNS_COLUMNS and the plugin's options.
REFUSED_INPUT_KEYS: dict[str, tuple[str | None, str | None]] = {
    # Built-in flags in key form, with their environment variables where they have one.
    "uut_serial": ("--uut-serial", "TESTERKIT_UUT_SERIAL"),
    "uut_serials": ("--uut-serials", None),
    "site": ("--site", None),
    "uut_part_number": ("--uut-part-number", "TESTERKIT_UUT_PART_NUMBER"),
    "uut_revision": ("--uut-revision", "TESTERKIT_UUT_REVISION"),
    "station": ("--station", None),
    "station_serial": ("--station-serial", None),
    "sequence": ("--sequence", None),
    "no_sequence": ("--no-sequence", None),
    "operator": ("--operator", None),
    "data_dir": ("--data-dir", None),
    "part": ("--part", None),
    "mock_instruments": ("--mock-instruments", "TESTERKIT_MOCK_INSTRUMENTS"),
    "no_mock_instruments": ("--no-mock-instruments", None),
    "auto_confirm": ("--auto-confirm", "TESTERKIT_AUTO_CONFIRM"),
    "fixture": ("--fixture", None),
    "fixture_serial": ("--fixture-serial", "TESTERKIT_FIXTURE_SERIAL"),
    "test_phase": ("--test-phase", "TESTERKIT_TEST_PHASE"),
    "test_profile": ("--test-profile", "TESTERKIT_TEST_PROFILE"),
    "no_test_profile": ("--no-test-profile", None),
    # Run columns a built-in flag fills under a different name (the Y216 field -> flag table).
    "uut_serial_number": ("--uut-serial", "TESTERKIT_UUT_SERIAL"),
    "station_definition": ("--station", None),
    "station_serial_number": ("--station-serial", None),
    "fixture_definition": ("--fixture", None),
    "fixture_serial_number": ("--fixture-serial", "TESTERKIT_FIXTURE_SERIAL"),
    # Every other run column: no flag fills it.
    **{
        column: (None, None)
        for column in (
            "run_id",
            "file_path",
            "session_id",
            "site_index",
            "site_name",
            "uut_identity_source",
            "station_name",
            "station_hostname",
            "station_manufacturer",
            "station_model",
            "station_utc_offset_minutes",
            "station_timezone",
            "machine_id",
            "config_hash",
            "fixture_manufacturer",
            "fixture_model",
            "outcome",
            "message",
            "started_at",
            "ended_at",
            "num_measurements",
            "num_steps",
            "sequence_id",
            "profile_id",
            "part_definition",
            "part_name",
            "part_revision",
            "station_location",
            "operator_name",
            "project_name",
            "git_commit",
            "git_branch",
            "git_remote",
            "python_version",
            "testerkit_version",
            "env_fingerprint",
            "duration_s",
        )
    },
}


def _refused_fix(key: str) -> str:
    """The fix line for a refused ``required_inputs:`` key: the flag and environment variable
    that set the value, when they exist (Y218 (41))."""
    flag, env = REFUSED_INPUT_KEYS[key]
    if flag and env:
        return f"use `{flag}` / `{env}` and drop the key"
    if flag:
        return f"use `{flag}` and drop the key"
    return f"TesterKit records `{key}` itself; drop the key"


class ProjectConfig(BaseModel):
    """Schema for testerkit.yaml project config files — all fields at root."""

    model_config = {"extra": "forbid"}

    name: str
    data_dir: str | None = None
    server: ServerConfig = Field(default_factory=ServerConfig)
    # Producer-local data options (buffering / push tuning + the files blob
    # backend; session liveness / will defaults).
    channels: ChannelOptions = Field(default_factory=ChannelOptions)
    files: FileOptions = Field(default_factory=FileOptions)
    session: SessionOptions = Field(default_factory=SessionOptions)
    stream: StreamTuning = Field(default_factory=StreamTuning)
    # Optional fallback station id when no ``--station`` is passed
    # and hostname auto-match doesn't fire.
    # Set this to a real station id in your project; leaving it
    # unset means session-start expects an explicit ``--station=<id>``
    # or a hostname match.
    default_station: str | None = None
    default_fixture: str | None = None
    # Sequence run when no ``--sequence`` is given and the command line names no
    # test paths; ``--no-sequence`` turns it off for one run.
    default_sequence: str | None = None
    default_profile: str | None = None
    mock_instruments: bool = False
    # Filled from ``profiles/<name>.yaml`` only; a ``profiles:`` key here is a load error.
    profiles: dict[str, ProfileConfig] = Field(default_factory=dict)
    required_inputs: dict[str, PromptConfig] = Field(default_factory=dict)
    multi_site: MultiSiteConfig = Field(default_factory=MultiSiteConfig)
    # Condition names the project uses (opt-in, for typo warnings and shared analytics names)
    # and units added to the shipped list; a clash with a shipped unit is a load error.
    dimensions: dict[str, ConditionName] = Field(default_factory=dict)
    units: dict[str, Unit] = Field(default_factory=dict)
    # What each phase requires, once for the whole repo; a phase with no entry uses the
    # built-in list (``execution/phase_policy.py``).
    phases: dict[str, PhasePolicy] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _check_retired_keys(cls, data: Any) -> Any:
        if isinstance(data, dict):
            profiles = data.get("profiles")
            # Built in code from loaded ProfileConfig objects is fine; written in YAML is not.
            if "profiles" in data and not (
                isinstance(profiles, dict)
                and all(isinstance(p, ProfileConfig) for p in profiles.values())
            ):
                raise ConfigError(
                    field="profiles",
                    problem="profiles are not declared in testerkit.yaml",
                    fix="write each one as profiles/<name>.yaml",
                )
            if "runner" in data:
                raise ConfigError(
                    field="runner",
                    problem="`runner:` is no longer a key",
                    fix="put pytest options in pytest.ini or pyproject.toml",
                )
        return data

    @model_validator(mode="before")
    @classmethod
    def _check_required_input_keys(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("required_inputs"), dict):
            for key in data["required_inputs"]:
                if key in REFUSED_INPUT_KEYS:
                    raise ConfigError(
                        field=f"required_inputs.{key}",
                        problem=f"{key} is a run value TesterKit sets itself",
                        fix=_refused_fix(key),
                    )
        return data

    @model_validator(mode="after")
    def _check_names_and_units(self) -> ProjectConfig:
        merge_names_and_units(get_names_and_units(), self.units)
        return self


ProfileStep.model_rebuild()
ProfileConfig.model_rebuild()
ProjectConfig.model_rebuild()
