"""Project-level configuration types.

Schema for ``testerkit.yaml`` project config files — flat, all fields at root.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ModelWrapValidatorHandler,
    StrictBool,
    ValidationError,
    field_validator,
    model_validator,
)

from testerkit.config_errors import (
    ConfigError,
    did_you_mean,
    raise_all,
)
from testerkit.models.config_problem import check_beside
from testerkit.models.data_options import ChannelOptions, FileOptions, SessionOptions, StreamTuning
from testerkit.models.names_and_units import (
    ConditionName,
    Unit,
    get_names_and_units,
    merge_names_and_units,
)
from testerkit.models.sequence import (
    Clearable,
    SequenceLimit,
    SkipValue,
    TimeoutSeconds,
    check_marks,
    reject_propagate,
    reject_timeout_key,
    unknown_key_error,
)
from testerkit.models.test_config import (
    MockEntry,
    PromptConfig,
    RetryConfig,
    SequenceSweepEntry,
    check_stations_key,
)
from testerkit.renamed import POLICIES

_PROFILE_RETIRED_KEYS: dict[str, str] = {
    "auto_confirm": "use `use_auto_answers:`",
    "facets": "set `test_phase:`; a profile is picked by name (--test-profile or default_profile)",
    "extends": "put the shared part in the sequence, and name that sequence with `sequence:`",
    "phase": "use `test_phase:`",
    "tests": "use `steps:` (one entry per step path of the profile's sequence)",
    "sequences": "use `sequence:` (a profile names one sequence)",
    "station_type": "use `stations:` (a list of station definition names)",
    "verify_requires_limit": "use `phases.<phase>.require_limits` in testerkit.yaml",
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
    for key in ("name", "test", "action", "sequence"):
        if key in data:
            raise ConfigError(
                field=f"steps.{step}.{key}",
                problem=f"a profile cannot change a step's `{key}:`",
                fix="a profile overrides a step's settings; it cannot add, rename or retarget one",
            )


class ProfileStep(Clearable):
    """One ``steps:`` entry of a profile: overrides for the step at one path.

    Every field is optional and applies only when written. Which fields the step
    accepts depends on the step's kind (test, call or prompt); the check against the
    profile's sequence names the step and the field.
    """

    model_config = ConfigDict(extra="forbid")

    limits: dict[str, SequenceLimit | None] = Field(
        default_factory=dict,
        description=(
            "Limits of the step's measurements, by name, in place of those of the "
            "sequence; `null` records the value without judging it."
        ),
    )
    params: dict[str, Any] = Field(
        default_factory=dict, description="Values that the test receives as arguments, by name."
    )
    sweeps: list[SequenceSweepEntry] = Field(
        default_factory=list,
        description="Values that the step is repeated with; every combination is one vector.",
    )
    mocks: list[MockEntry] = Field(
        default_factory=list, description="What is mocked in this step, and what the mock returns."
    )
    retry: RetryConfig | None = Field(
        default=None, description="How often and when the step is tried again."
    )
    prompts: dict[str, PromptConfig | None] = Field(
        default_factory=dict,
        description=(
            "Questions that the test asks the operator, by name, in place of those of the "
            "sequence; `null` removes one."
        ),
    )
    characteristics: list[str] = Field(
        default_factory=list,
        description=(
            "Characteristics of the part that the step tests, by name; the step uses the "
            "connections at their pins."
        ),
    )
    connections: list[str] | dict[str, Any] | None = Field(
        default=None,
        description=(
            "Connections that the step uses: a list of names from the fixture, or the "
            "channels of each instrument role."
        ),
    )
    requires: list[str] = Field(
        default_factory=list,
        description=(
            "Names of the steps that must have ended as passed or done before this one "
            "runs; otherwise it is skipped."
        ),
    )
    roles: dict[str, str | None] = Field(
        default_factory=dict,
        description=(
            "Which instrument of the station the step uses for a role that the test names; "
            "`null` removes the one that the sequence sets."
        ),
    )
    description: str | None = Field(default=None, description="What the step does, as free text.")
    auto_answers: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Answers that TesterKit gives by itself, by the name of the prompt, when a "
            "run uses auto answers."
        ),
    )
    marks: list[dict[str, Any]] = Field(
        default_factory=list,
        description="`pytest` marks of plugins, such as `flaky`, each with its value.",
    )
    on_fail: Literal["continue", "stop"] | None = Field(
        default=None, description="What happens after the step failed: `continue` or `stop`."
    )
    on_error: Literal["continue", "stop"] | None = Field(
        default=None, description="What happens after an error in the step: `continue` or `stop`."
    )
    timeout_seconds: TimeoutSeconds = Field(
        default=None,
        description=(
            "Seconds that the step may take before it is stopped, or one run of the sequence "
            "that the step calls; waiting for an operator doesn't count."
        ),
    )
    skip: SkipValue = Field(
        default=None,
        description=(
            "`true` or a reason skips the step; `false` runs a step that the sequence skips."
        ),
    )
    prompt: PromptConfig | None = Field(
        default=None,
        description="Question of a prompt step, in place of the whole one in the sequence.",
    )
    auto_answer: Any = Field(
        default=None,
        description=(
            "Answer of a prompt step that TesterKit gives by itself when a run answers "
            "prompts automatically."
        ),
    )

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


class ProfileConfig(Clearable):
    """A profile: one flat file that picks a run's phase, fixture and sequence and overrides
    the sequence's steps by path.

    ``sequence`` names the sequence a run of the profile runs; ``params`` set that
    sequence's interface defaults and ``roles`` map its role names to the station's
    (both need ``sequence``). ``steps`` is keyed by step path: ``name``, or
    ``call/child`` inside a call. A profile without ``sequence`` may still carry ``steps``
    for the plain run's tests (a test name, ``Class/method`` or a pytest node id).
    """

    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(
        default=None, description="What the profile is for, as free text."
    )
    test_phase: str | None = Field(
        default=None,
        description=(
            "Phase that the run belongs to when no option names one, such as `production`."
        ),
    )
    sequence: str | None = Field(
        default=None,
        description=(
            "Sequence that the profile runs: its file name in `sequences/` without `.yaml`."
        ),
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Values for the params of the sequence, by name; needs `sequence`.",
    )
    roles: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Which instrument of the station the sequence uses for each of its roles; "
            "needs `sequence`."
        ),
    )
    steps: dict[str, ProfileStep] = Field(
        default_factory=dict,
        description="Settings that the profile changes, by the name of the step.",
    )
    stations: list[str] | None = Field(
        default=None,
        description=(
            "Stations that the profile may run on, by file name; a run on another one "
            "doesn't start."
        ),
    )
    fixture: str | None = Field(
        default=None,
        description=(
            "Fixture that the run uses when no option names one: its file name in "
            "`fixtures/` without `.yaml`."
        ),
    )
    mock_instruments: bool | None = Field(
        default=None,
        description=(
            "`true` runs with mocks in place of the instruments, `false` with real ones; "
            "left out, the setting of the project."
        ),
    )
    use_auto_answers: bool | None = Field(
        default=None, description="`true` gives the auto answers, so nothing is asked."
    )
    on_fail: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after a step failed: `continue` or `stop`, where a step doesn't "
            "say otherwise; needs a sequence."
        ),
    )
    on_error: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after an error in a step: `continue` or `stop`, where a step "
            "doesn't say otherwise; needs a sequence."
        ),
    )
    timeout_seconds: TimeoutSeconds = Field(
        default=None,
        description=(
            "Seconds that the whole sequence of the run may take, in place of the value at the "
            "top of the sequence; needs a sequence."
        ),
    )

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

    @model_validator(mode="wrap")
    @classmethod
    def _say_which_keys(
        cls, data: Any, handler: ModelWrapValidatorHandler[ProfileConfig]
    ) -> ProfileConfig:
        try:
            return handler(data)
        except ValidationError as exc:
            error = unknown_key_error(exc, cls, "a profile")
            if error is None:
                raise
            raise error from exc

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
    version: str | None = None
    """What a save over the file needs."""


class MultiSiteConfig(BaseModel):
    """Multi-site orchestration knobs.

    Surfaced as ``multi_site:`` in ``testerkit.yaml``; consumed by the
    orchestrator path that spawns one pytest child per site.
    """

    model_config = {"extra": "forbid"}

    child_grace_seconds: float = Field(
        default=5.0,
        ge=0,
        description=(
            "Seconds that each site has to disconnect its instruments after Ctrl-\\, "
            "before it is ended by force."
        ),
    )


PolicyName = Literal[
    "require_limits",
    "require_uut_serial_number",
    "require_inputs",
    "require_committed_files",
    "require_all_steps",
    "require_real_hardware",
    "require_operator_answers",
    "require_fixture_serial_number",
    "require_calibration",
    "require_characteristics",
    "require_band_coverage",
]

# The phase that requires nothing unless its settings say otherwise, and needs no entry.
DEVELOPMENT = "development"

# What every other phase requires unless a setting turns it off.
DEFAULT_ON: tuple[PolicyName, ...] = (
    "require_limits",
    "require_uut_serial_number",
    "require_inputs",
    "require_committed_files",
    "require_all_steps",
    "require_real_hardware",
    "require_operator_answers",
)


def defaults_for(phase: str) -> tuple[PolicyName, ...]:
    """The policies on in *phase* when nothing is written: none in ``development``, and
    :data:`DEFAULT_ON` in every other phase. The one place the two sets differ."""
    return () if phase == DEVELOPMENT else DEFAULT_ON


_RETIRED_PHASE_KEYS = ("calibration", "limits", "traceability", "guardband_pct", "tur_min")


class PhasePolicy(BaseModel):
    """The settings of one phase: ``phases.<phase>`` in ``testerkit.yaml``.

    Each setting is yes or no. One that is left out keeps its default: off in
    ``development``; in every other phase on for the serial, the required inputs, the
    limit, committed files, all steps selected, real hardware and the operator's answers,
    off for the rest. A phase with nothing under it lists the name, so a run of it says nothing
    about an unlisted phase.
    """

    model_config = ConfigDict(extra="forbid")

    require_limits: StrictBool | None = Field(
        default=None,
        description="Each `verify` must have a limit; without one the step ends with an error.",
    )
    require_uut_serial_number: StrictBool | None = Field(
        default=None, description="The run must have the serial number of the unit."
    )
    require_inputs: StrictBool | None = Field(
        default=None, description="Each of the `required_inputs` must have a value."
    )
    require_committed_files: StrictBool | None = Field(
        default=None, description="The files that the run uses must be committed to git."
    )
    require_all_steps: StrictBool | None = Field(
        default=None, description="The run must contain all steps of its sequence."
    )
    require_real_hardware: StrictBool | None = Field(
        default=None,
        description="The run must use real instruments: no mock instruments and no `mocks:`.",
    )
    require_operator_answers: StrictBool | None = Field(
        default=None,
        description="A person must answer the run's prompts: auto answers are refused.",
    )
    require_fixture_serial_number: StrictBool | None = Field(
        default=None,
        description=(
            "The run must have the serial number of the fixture, when the fixture is `serialized`."
        ),
    )
    require_calibration: StrictBool | None = Field(
        default=None,
        description=(
            "The calibration of each real instrument must not have expired, or the run "
            "doesn't start."
        ),
    )
    require_characteristics: StrictBool | None = Field(
        default=None,
        description=("Each reading must name a characteristic of the part, or the step fails."),
    )
    require_band_coverage: StrictBool | None = Field(
        default=None,
        description="The instruments must state their accuracy for all conditions of the part.",
    )

    @model_validator(mode="wrap")
    @classmethod
    def _check_raw(cls, data: Any, handler: ModelWrapValidatorHandler[PhasePolicy]) -> PhasePolicy:
        if data is None:
            return handler({})
        if not isinstance(data, dict):
            return handler(data)
        known = get_args(PolicyName)
        found: list[ConfigError] = []
        for key, value in data.items():
            if key in known and value is None:
                found.append(
                    ConfigError(
                        field=str(key),
                        problem=f"`{key}:` has no value",
                        fix=f"write `{key}: true` or `{key}: false`, or leave it out",
                    )
                )
            elif key in POLICIES:
                new = POLICIES[key]
                more = (
                    ". A pin alone no longer meets it: each reading names a characteristic"
                    if new == "require_characteristics"
                    else ""
                )
                found.append(
                    ConfigError(
                        field=key,
                        problem=f"`{key}` is now `{new}`{more}",
                        fix=f"write `{new}: true` or `{new}: false` in its place",
                    )
                )
            elif key in _RETIRED_PHASE_KEYS:
                found.append(
                    ConfigError(
                        field=key,
                        problem=f"`{key}:` is no longer a phase key",
                        fix="turn each policy on or off: `<policy>: true`",
                    )
                )
            elif key not in known and key != "require":
                hint = did_you_mean(str(key), known)
                found.append(
                    ConfigError(
                        field=str(key),
                        problem=f"unknown policy {key!r}",
                        fix=(f"did you mean {hint!r}? " if hint else "")
                        + f"choose from: {', '.join(known)}",
                    )
                )
        refused = {error.field for error in found}
        rest = {key: value for key, value in data.items() if str(key) not in refused}
        return check_beside(data, handler, found, rest)

    def setting(self, name: PolicyName, phase: str) -> bool:
        """Whether *phase* with these settings requires *name*."""
        written = getattr(self, name)
        if written is not None:
            return written
        return name in defaults_for(phase)

    def complete(self, phase: str) -> PhasePolicy:
        """These settings with every default filled in, as a run of *phase* records them."""
        return PhasePolicy(**{name: self.setting(name, phase) for name in get_args(PolicyName)})


def _require_conversion(phase: str, names: Any) -> ConfigError:
    """The error for a ``require:`` list, saying what to write in its place."""
    written = [names] if isinstance(names, str) else names
    named = [str(n) for n in written] if isinstance(written, list) else []
    pin_was_enough = "require_characteristics" in [POLICIES.get(n) for n in named]
    named = [POLICIES.get(n, n) for n in named]
    listed = [n for n in named if n in get_args(PolicyName)]
    unknown = [n for n in named if n not in listed]
    # The list replaced the defaults, so a default it left out is written off.
    listable = ("require_limits", "require_uut_serial_number", "require_inputs")
    was_on = [name for name in listable if name in defaults_for(phase)]
    lines = [f"{name}: true" for name in listed]
    lines += [f"{name}: false" for name in was_on if name not in listed]
    return ConfigError(
        field=f"phases.{phase}.require",
        problem="`require:` is no longer a key; a phase has one yes/no setting per policy",
        fix=f"write instead, under phases.{phase}:\n"
        + "\n".join(f"    {x}" for x in lines)
        + "".join(f"\nand leave out {n!r}, which is not a policy" for n in unknown)
        + (
            "\nA pin alone no longer meets require_characteristics: each reading names a "
            "characteristic"
            if pin_was_enough
            else ""
        ),
    )


class ServerConfig(BaseModel):
    """TesterKit cloud server connection settings — ``server:`` in ``testerkit.yaml``.

    Consulted by ``testerkit connect`` / ``testerkit forward`` for URL
    resolution (``--url`` → ``$TESTERKIT_SERVER_URL`` → this field → the global
    config written by a prior ``testerkit connect``). The machine's auth
    token never lives here — it is issued by the device-authorization flow
    and stored only in the global credential store, never in a project file.
    """

    model_config = {"extra": "forbid"}

    url: str | None = Field(
        default=None,
        description=(
            "Address of the server that `testerkit connect` and `testerkit forward` use "
            "when no option or environment variable names one."
        ),
    )


# Keys `required_inputs:` may not declare (Y202, Y218 (41)): every run column and every
# built-in TesterKit flag in key form, minus the two it may fill (Y180). Each maps to the
# flag and environment variable that set it, where they exist. A test keeps this in step
# with RUNS_COLUMNS and the plugin's options.
REFUSED_INPUT_KEYS: dict[str, tuple[str | None, str | None]] = {
    # Built-in flags in key form, with their environment variables where they have one.
    "uut_serial": ("--uut-serial-number", "TESTERKIT_UUT_SERIAL_NUMBER"),
    "uut_serials": ("--uut-serial-numbers", None),
    "uut_serial_numbers": ("--uut-serial-numbers", None),
    "site": ("--site", None),
    "uut_part_number": ("--uut-part-number", "TESTERKIT_UUT_PART_NUMBER"),
    "uut_revision": ("--uut-revision", "TESTERKIT_UUT_REVISION"),
    "station": ("--station-definition", None),
    "station_serial": ("--station-serial-number", None),
    "sequence": ("--sequence", None),
    "no_sequence": ("--no-sequence", None),
    "operator": ("--operator", None),
    "data_dir": ("--data-dir", None),
    "part": ("--uut-part-number", "TESTERKIT_UUT_PART_NUMBER"),
    "mock_instruments": ("--mock-instruments", "TESTERKIT_MOCK_INSTRUMENTS"),
    "no_mock_instruments": ("--no-mock-instruments", None),
    "use_auto_answers": ("--use-auto-answers", "TESTERKIT_USE_AUTO_ANSWERS"),
    # The old name, kept only to say what replaces it.
    "auto_confirm": ("--use-auto-answers", "TESTERKIT_USE_AUTO_ANSWERS"),
    "rehearse": ("--rehearse", None),
    "run_rehearsal": ("--rehearse", None),
    "fixture": ("--fixture-definition", None),
    "fixture_serial": ("--fixture-serial-number", "TESTERKIT_FIXTURE_SERIAL_NUMBER"),
    "test_phase": ("--test-phase", "TESTERKIT_TEST_PHASE"),
    "test_profile": ("--test-profile", "TESTERKIT_TEST_PROFILE"),
    "no_test_profile": ("--no-test-profile", None),
    # Run columns a built-in flag fills under a different name (the Y216 field -> flag table).
    "uut_serial_number": ("--uut-serial-number", "TESTERKIT_UUT_SERIAL_NUMBER"),
    "station_definition": ("--station-definition", None),
    "station_serial_number": ("--station-serial-number", None),
    "fixture_definition": ("--fixture-definition", None),
    "fixture_serial_number": ("--fixture-serial-number", "TESTERKIT_FIXTURE_SERIAL_NUMBER"),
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
            "run_config_uri",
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
            "duration_seconds",
        )
    },
}


def _no_limit_schema(schema: dict[str, Any]) -> None:
    """An editor marks a ``limit`` on a required input, as loading refuses it (Y327)."""
    no_limit = {"properties": {"limit": {"type": "null"}}}
    schema["additionalProperties"] = {"allOf": [schema["additionalProperties"], no_limit]}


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

    name: str = Field(description="Name of the project, saved with each run.")
    data_dir: str | None = Field(
        default=None,
        description=(
            "Folder where runs and recordings are saved; left out, a folder for your user account."
        ),
    )
    server: ServerConfig = Field(
        default_factory=ServerConfig, description="Server that receives the results."
    )
    channels: ChannelOptions = Field(
        default_factory=ChannelOptions, description="Settings for recording channels."
    )
    files: FileOptions = Field(
        default_factory=FileOptions,
        description="Settings for saved files such as pictures and waveforms.",
    )
    session: SessionOptions = Field(
        default_factory=SessionOptions, description="Settings for closing sessions that were lost."
    )
    stream: StreamTuning = Field(
        default_factory=StreamTuning, description="Settings for long recordings."
    )
    default_station: str | None = Field(
        default=None,
        description=(
            "Station that a run uses when neither an option nor the name of the computer picks one."
        ),
    )
    default_fixture: str | None = Field(
        default=None,
        description="Fixture that a run uses when neither an option nor the profile names one.",
    )
    default_sequence: str | None = Field(
        default=None,
        description="Sequence that a run uses when neither an option nor the profile names one.",
    )
    default_profile: str | None = Field(
        default=None, description="Profile that a run uses when no option names one."
    )
    mock_instruments: bool = Field(
        default=False,
        description=(
            "`true` runs with mocks in place of the instruments, when neither an option "
            "nor the profile says otherwise."
        ),
    )
    # Filled from ``profiles/<name>.yaml`` only; a ``profiles:`` key here is a load error.
    profiles: dict[str, ProfileConfig] = Field(
        default_factory=dict,
        description="Not a key of this file: each profile is a file of its own in `profiles/`.",
    )
    required_inputs: dict[str, PromptConfig] = Field(
        default_factory=dict,
        description=(
            "Questions that are asked when a run starts, by name, such as an order "
            "number, with every key of a prompt except `limit`; the answers are saved with the run."
        ),
        json_schema_extra=_no_limit_schema,
    )
    multi_site: MultiSiteConfig = Field(
        default_factory=MultiSiteConfig,
        description="Settings for testing several units at the same time.",
    )
    condition_names: dict[str, ConditionName] = Field(
        default_factory=dict,
        description=(
            "Names of the conditions that the project uses; TesterKit warns about a `when:` "
            "name that is close to a listed one but not the same."
        ),
    )
    units: dict[str, Unit] = Field(
        default_factory=dict,
        description="Units of your own, by symbol, besides the ones that TesterKit knows.",
    )
    phases: dict[str, PhasePolicy] = Field(
        default_factory=dict,
        description="Phases besides `development`, by name, each with what it asks of a run.",
    )

    @model_validator(mode="wrap")
    @classmethod
    def _check_retired_keys(
        cls, data: Any, handler: ModelWrapValidatorHandler[ProjectConfig]
    ) -> ProjectConfig:
        if not isinstance(data, dict):
            return handler(data)
        refused: list[ConfigError] = []
        rest = dict(data)  # without what is refused, to find the other problems too
        if "dimensions" in data:
            del rest["dimensions"]
            refused.append(
                ConfigError(
                    field="dimensions",
                    problem="`dimensions:` is no longer a key",
                    fix="rename it to `condition_names:`",
                )
            )
        phases = data.get("phases")
        if isinstance(phases, dict):
            rest["phases"] = dict(phases)
            for phase, policy in phases.items():
                if not str(phase or "").strip():
                    del rest["phases"][phase]
                    refused.append(
                        ConfigError(
                            field="phases",
                            problem="a phase has an empty name",
                            fix="name the phase, or remove the entry",
                        )
                    )
                elif isinstance(policy, dict) and "require" in policy:
                    rest["phases"][phase] = {k: v for k, v in policy.items() if k != "require"}
                    refused.append(_require_conversion(str(phase), policy["require"]))
        profiles = data.get("profiles")
        # Built in code from loaded ProfileConfig objects is fine; written in YAML is not.
        if "profiles" in data and not (
            isinstance(profiles, dict)
            and all(isinstance(p, ProfileConfig) for p in profiles.values())
        ):
            del rest["profiles"]
            refused.append(
                ConfigError(
                    field="profiles",
                    problem="profiles are not declared in testerkit.yaml",
                    fix="write each one as profiles/<name>.yaml",
                )
            )
        if "runner" in data:
            del rest["runner"]
            refused.append(
                ConfigError(
                    field="runner",
                    problem="`runner:` is no longer a key",
                    fix="put pytest options in pytest.ini or pyproject.toml",
                )
            )
        inputs = data.get("required_inputs")
        if isinstance(inputs, dict):
            rest["required_inputs"] = dict(inputs)
            for key, prompt in inputs.items():
                if key in REFUSED_INPUT_KEYS:
                    del rest["required_inputs"][key]
                    refused.append(
                        ConfigError(
                            field=f"required_inputs.{key}",
                            problem=f"{key} is a run value TesterKit sets itself",
                            fix=_refused_fix(key),
                        )
                    )
                    continue
                limit = prompt.get("limit") if isinstance(prompt, dict) else None
                if limit is not None or getattr(prompt, "limit", None) is not None:  # Y327
                    if isinstance(prompt, dict):
                        rest["required_inputs"][key] = {
                            k: v for k, v in prompt.items() if k != "limit"
                        }
                    else:
                        del rest["required_inputs"][key]
                    refused.append(
                        ConfigError(
                            field=f"required_inputs.{key}.limit",
                            problem="a required input is asked before the first step and not "
                            "judged, so a limit has no effect",
                            fix="remove `limit:`; to judge an answer, ask for it in a step with "
                            "`prompt:`",
                        )
                    )
        return check_beside(data, handler, refused, rest)

    @field_validator("units")
    @classmethod
    def _check_names_and_units(cls, units: dict[str, Unit]) -> dict[str, Unit]:
        try:
            merge_names_and_units(get_names_and_units(), units)
        except ConfigError as exc:
            # The field is named from the file's top; a field validator adds ``units`` itself.
            found = [
                ConfigError(
                    field=(e.field or "").removeprefix("units."), problem=e.problem, fix=e.fix
                )
                for e in (exc, *exc.also)
            ]
            raise_all(found)
        return units


ProfileStep.model_rebuild()
ProfileConfig.model_rebuild()
ProjectConfig.model_rebuild()
