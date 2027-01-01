"""Data models for test results."""

from __future__ import annotations

import socket
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator

from testerkit.config_errors import ConfigError
from testerkit.models.test_config import Limit


def _utcnow() -> datetime:
    """Return current UTC datetime (timezone-aware)."""
    return datetime.now(UTC)


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware.

    Naive inputs are assumed UTC (the server's storage convention) and
    stamped without shifting the wall-clock value; aware inputs are
    converted to UTC. The server only ever reasons in UTC, so every
    datetime crossing a receive/parse boundary passes through here.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def as_time(value: datetime | str | None, name: str) -> datetime | None:
    """The time *value* in UTC, also when it is given as text, such as ``"2026-12-24"``.

    A time without an offset is UTC, as with a ``datetime``.

    Raises:
        ValueError: the text is not a date or a time.
    """
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            raise ValueError(
                f"{name}={value!r} is not a date or a time; write it as "
                '"2026-12-24" or "2026-12-24T13:30:00"'
            ) from None
    return None if value is None else ensure_utc(value)


class Outcome(StrEnum):
    """Canonical terminal outcome of a measurement / step / run.

    All values are past participles — outcomes are retrospective by
    construction (the row reflects what happened). Each runner adapter
    translates its native signals into these. Pytest's own
    ``passed`` / ``failed`` / ``skipped`` / ``error`` mostly map by
    casing; bare-assert failures and ``pytest.skip()`` flow through
    ``pytest_runtest_makereport``.

    Producer story:

    * ``PASSED`` — measurement value met its limit. Producer:
      ``execution.verify._compute_outcome`` when ``value in limit``;
      pytest ``passed`` propagates when no measurement-level outcome
      contradicts.
    * ``FAILED`` — measurement violated its limit OR the test failed an
      assertion or called ``pytest.fail``. Producer: ``_compute_outcome`` when ``value not in
      limit``; ``pytest_runtest_makereport`` escalates ``step.outcome``
      to ``FAILED`` when pytest reports ``failed`` and no measurement
      already failed.
    * ``ERRORED`` — exception during execution (no failed check).
      Producer: pytest ``error`` (setup/teardown failures); during the call,
      an exception that is neither an ``AssertionError`` nor the test's own
      ``pytest.fail``; ``_compute_outcome`` when value is ``None``
      (couldn't measure → can't judge).
    * ``SKIPPED`` — explicit skip by operator/marker/condition.
      Producer: pytest ``skipped`` (``pytest.skip()`` /
      ``@pytest.mark.skip`` / skipif); ``VectorBuilder.skip()`` on the
      catch-all client API.
    * ``DONE`` — recorded value, no judgment evaluated. Producer:
      plain ``logger.measure(name, value)`` (no limit, no verify) —
      the recorder semantic. Setup/action / characterization-mode
      measurements that explicitly aren't being judged. Test engineers
      reject ``PASSED`` for un-judged actions ("don't call my setup a
      pass") — this is the answer.
    * ``TERMINATED`` — someone stopped the run and cleanup was
      attempted (fixtures torn down, parquet finalized); it does not say
      cleanup worked: a cleanup step that broke is named in the run's
      message, and the run stays ``TERMINATED``. The
      "expected, mid-flight, but graceful" stop. TestStand calls this
      Terminated; we follow that convention so test engineers
      crossing over from TestStand/WATS recognize the semantics.
      Producer: ``pytest_keyboard_interrupt`` once we've confirmed
      teardown ran; ``connect.__exit__`` on KeyboardInterrupt /
      SystemExit; SIGTERM handler when the cleanup chain completed.
    * ``ABORTED`` — terminated WITHOUT cleanup. Reserved for the
      no-safe-state case: the close()-time fallback when no
      ``RunEnded`` was ever emitted, partial signal-handler exits,
      etc. When you see Aborted in a report it means the rig may
      not be in a known state — operator should physically check.
      Producer: ``the materializer`` fallback;
      ``RunBuilder.abort()`` on the catch-all client.

    Note on the "not started" case: there is no ``Planned`` value.
    A step that pytest collected but never executed is signaled by
    ``outcome is None`` at finalize time — the field-missingness IS
    the receipt. The display layer derives "Not Started" from
    ``outcome is None`` plus the run's finalized state.
    """

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERRORED = "errored"
    TERMINATED = "terminated"
    ABORTED = "aborted"
    DONE = "done"

    @property
    def severity(self) -> int:
        """Severity rank for cascade ordering. Worst wins.

        ``ABORTED`` (7) > ``TERMINATED`` (6) > ``ERRORED`` (5) >
        ``FAILED`` (4) > ``PASSED`` (3) > ``DONE`` (2) > ``SKIPPED``
        (1). See :func:`escalate_outcome` for the rationale.

        ``None`` (no outcome stamped yet) is treated as
        severity ``-1`` by :func:`escalate_outcome` — anything
        wins over an unjudged row.
        """
        return _OUTCOME_SEVERITY[self]


_OUTCOME_SEVERITY: dict[Outcome, int] = {
    Outcome.ABORTED: 7,
    Outcome.TERMINATED: 6,
    Outcome.ERRORED: 5,
    Outcome.FAILED: 4,
    Outcome.PASSED: 3,
    Outcome.DONE: 2,
    Outcome.SKIPPED: 1,
}

# Drift guard: every Outcome variant must have a severity rank. Catches
# the common bug where a new variant is added but the dict isn't updated.
assert set(Outcome) == set(_OUTCOME_SEVERITY), (
    f"_OUTCOME_SEVERITY is missing ranks for: {set(Outcome) - set(_OUTCOME_SEVERITY)}"
)


def saved_run_outcome(outcome: Outcome | None, *, ended: bool) -> Outcome | None:
    """The outcome of a saved run.

    A run that ended without one had nothing judged, so it is ``done``. A run that hasn't
    ended has none.
    """
    if outcome is None and ended:
        return Outcome.DONE
    return outcome


def escalate_outcome(
    current: Outcome | None,
    incoming: Outcome | None,
) -> Outcome | None:
    """Return the worse (higher-severity) of two outcomes.

    Severity, worst first:
    ``ABORTED > TERMINATED > ERRORED > FAILED > PASSED > DONE > SKIPPED``,
    with ``None`` ranked below everything ("never judged").

    Use this everywhere outcome cascading is needed (vector → step → run)
    to keep severity logic in one place. Reading the ladder:

    * ``ABORTED`` preempts everything — when cleanup didn't run, the
      operator needs to know the rig isn't in a known state.
    * ``TERMINATED`` beats ``ERRORED`` — a person ending the run is "louder"
      than a test-code blow-up, and a broken cleanup must not hide that
      the run did not end because of it.
    * ``ERRORED`` beats ``FAILED`` — an unexpected blow-up is worse than
      a judged-bad value.
    * ``PASSED`` beats ``DONE`` — an actual verdict outranks a recorded-
      but-unjudged value.
    * Any concrete outcome beats ``None`` — the row was unjudged and
      now has a verdict.
    """
    cur_sev = current.severity if current is not None else -1
    inc_sev = incoming.severity if incoming is not None else -1
    return current if cur_sev >= inc_sev else incoming


def summarize_site_outcomes(outcomes: Iterable[Outcome | None]) -> str:
    """The sites of a multi-site run counted by outcome, such as ``3 sites: 2 passed, 1 failed``.

    Least severe first, whatever order the sites ended in, so the same outcomes always read
    the same. One wording for the launch message and the pytest final line (Y218 (131), (147)).
    """
    counts: dict[Outcome | None, int] = {}
    total = 0
    for outcome in outcomes:
        counts[outcome] = counts.get(outcome, 0) + 1
        total += 1
    summary = ", ".join(
        f"{n} {outcome.value if outcome else 'no outcome'}"
        for outcome, n in sorted(
            counts.items(), key=lambda item: item[0].severity if item[0] else -1
        )
    )
    return f"{total} site{'s' if total != 1 else ''}: {summary}"


def _vector_identity(step: TestStep) -> int | str | None:
    """The index of the vector a step ran: what tells the vectors of one sequence step apart.

    Vectors of one sequence step share ``step_path`` and ``step_target``, so the vector's
    index (never its condition values, which can repeat) separates them; a retry runs the
    same vector, so it has the same index. A step that loops over the ``vectors`` fixture runs
    every vector in one item, and its setup can fail before it has any, so the item itself
    tells its attempts apart.
    """
    if step._loop_item is not None:
        return step._loop_item
    return step.vectors[0].index if step.vectors else None


# The step types that run the code of a test: an ``action`` records and retries like a ``test``.
_CODE_STEP_TYPES = ("test", "action")


def final_attempts(steps: Iterable[TestStep]) -> list[TestStep]:
    """The step records that count: the LAST attempt of each step and vector.

    Groups steps by ``(step_path, step_target)`` and the vector they ran, so multiple attempts
    of the same step (``testerkit_retry`` / ``pytest-rerunfailures``) collapse to one. The last
    attempt is the step's result, as pytest-rerunfailures and the STDF retest convention have
    it. Steps whose ``step_type`` is not ``"test"`` or ``"action"`` (container steps,
    autouse-wrapped cleanup) are not collapsed: each is its own group. Steps with
    ``outcome is None`` (no verdict yet) are left out.
    """
    # Modern Python dicts preserve insertion order; a single dict is
    # enough to bucket-by-step AND remember which bucket came first.
    groups: dict[Any, list[TestStep]] = {}
    for step in steps:
        if step.outcome is None:
            continue
        key: Any = (
            (step.step_path, step.step_target, _vector_identity(step))
            if step.step_type in _CODE_STEP_TYPES
            else id(step)
        )
        groups.setdefault(key, []).append(step)
    return [bucket[-1] for bucket in groups.values()]


def retry_aware_rollup(steps: Iterable[TestStep]) -> Outcome | None:
    """Roll up step outcomes for a parent container (class step / run).

    Only each step's final attempt counts (see :func:`final_attempts`); the final attempts are
    escalated via the severity ladder.
    """
    result: Outcome | None = None
    for step in final_attempts(steps):
        result = escalate_outcome(result, step.outcome)
    return result


class RefusesOldNames(BaseModel):
    """A field's old name is an error that gives the new one: passed to the constructor, where it
    would otherwise be ignored without a word, and read as an attribute."""

    renamed_fields: ClassVar[Mapping[str, str]] = {}

    @model_validator(mode="before")
    @classmethod
    def _refuse_old_names(cls, data: Any) -> Any:
        if isinstance(data, Mapping):
            for old, new in cls.renamed_fields.items():
                if old in data:
                    raise ConfigError(
                        field=old,
                        problem=f"{cls.__name__} has no {old!r}; it is now {new!r}",
                        fix=f"pass {new!r}",
                    )
        return data

    # Not seen by a type checker, which would take it to mean that any attribute exists.
    if not TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any:
            new = type(self).renamed_fields.get(name)
            if new:
                raise AttributeError(f"{type(self).__name__} has no {name!r}; it is now {new!r}")
            return super().__getattr__(name)


def refuse_old_value_type(owner: str, value_type: str | None) -> None:
    """Refuse a `value_type` word of 0.7, naming the current one, for data that was not saved by
    0.7: what a reader of its files upgraded has the current words."""
    if value_type is None:
        return
    shape, colon, leaf = value_type.partition(":")
    if value_type == "struct":
        new = "dict"
    elif value_type == "scalar:any":
        new = None  # no one word: it is the type of the value
    elif colon and shape in ("scalar", "array"):
        new = "list" if leaf == "any" else leaf if shape == "scalar" else f"list[{leaf}]"
    else:
        return
    problem = f"{owner} has no value_type {value_type!r}"
    raise ConfigError(
        field="value_type",
        problem=f"{problem}; it is now {new!r}" if new else problem,
        fix=f"pass {new!r}" if new else "pass the type of the value, such as 'float' or 'datetime'",
    )


class Measurement(RefusesOldNames):
    """A single measurement with optional limit checking."""

    renamed_fields: ClassVar[Mapping[str, str]] = {"timestamp": "measured_at"}

    name: str
    step_path: str = ""
    value: float | None
    unit: str | None = None
    limit_low: float | None = None
    limit_high: float | None = None
    limit_nominal: float | None = None
    outcome: Outcome | None = None
    characteristic: str | None = None  # Characteristic ID for structured traceability
    spec_ref: str | None = None  # Human-readable spec reference with conditions
    limit_comparator: str | None = None  # ATML comparator: EQ, NE, GE, LE, GELE, etc.
    measured_at: datetime = Field(default_factory=_utcnow)

    # Traceability (ATML: signal routing)
    uut_pin: str | None = None  # Which UUT pin was measured
    instrument_role: str | None = None  # Station role name (e.g., "dmm_main")
    instrument_channel: str | None = None  # Channel on instrument (e.g., "CH1")
    fixture_connection: str | None = None  # Fixture connection name (e.g., "VOUT")

    def check_limit(self) -> Outcome:
        """Evaluate value against the row's limit fields; set + return outcome.

        Single judgment path: rebuilds a :class:`Limit` from the
        stamped row fields via :meth:`Limit.from_row` and delegates
        the comparator-aware check to ``Limit.__contains__``. The
        same path :func:`testerkit.execution.verify._compute_outcome`
        uses, just starting from a row instead of a Limit object.

        Outcomes:

        * ``ERRORED`` — value is None (couldn't measure → can't judge).
        * ``DONE`` — no limit fields stamped (recorder semantic).
        * ``PASSED`` / ``FAILED`` — value evaluated against the
          reconstructed limit per its comparator.
        """
        if self.value is None:
            self.outcome = Outcome.ERRORED
            return self.outcome
        limit = Limit.from_row(
            low=self.limit_low,
            high=self.limit_high,
            nominal=self.limit_nominal,
            unit=self.unit,
            comparator=self.limit_comparator,
            characteristic=self.characteristic,
            spec_ref=self.spec_ref,
        )
        if limit is None:
            self.outcome = Outcome.DONE
            return self.outcome
        self.outcome = Outcome.PASSED if self.value in limit else Outcome.FAILED
        return self.outcome


class TestVector(RefusesOldNames):
    """A test vector execution with its inputs and outputs.

    Represents a single execution of a test with specific input values.
    Parameters are stored once here, not duplicated on each measurement.

    This is the primary unit of test execution: the framework expands
    vectors from config (product, zip, range, nested loops) and iterates
    over them, calling the test function for each.

    Hierarchy:
        TestRun
        └── TestStep (one per pytest test function)
            └── TestVector[] (one per param set, expanded from config)
                └── Measurement[] (values captured in that vector)

    Data categories:
        - inputs: Configuration - commanded values, setpoints, settings
        - outputs: Measured context, environmental readings, raw data
        - measurements: The actual test results (always scalars)
    """

    __test__ = False  # Prevent pytest collection
    renamed_fields = {
        "params": "inputs",
        "observations": "outputs",
        "param_units": "input_units",
        "param_source_methods": "input_source_methods",
        "observation_units": "output_units",
        "observation_pins": "output_pins",
        "observation_source_methods": "output_source_methods",
    }

    id: UUID = Field(default_factory=uuid4)
    test_step_id: UUID | None = None  # FK to parent TestStep
    index: int = 0  # 0-based index in the parameter expansion
    inputs: dict[str, Any] = Field(default_factory=dict)  # Input values
    outputs: dict[str, Any] = Field(default_factory=dict)  # Output values
    # Optional engineering unit per input / output name → the IO entry's unit field.
    input_units: dict[str, str] = Field(default_factory=dict)
    output_units: dict[str, str] = Field(default_factory=dict)
    output_pins: dict[str, str] = Field(default_factory=dict)
    # How each input / output was captured (``operator`` / ``auto_answer``); a name not
    # listed was written by code.
    input_source_methods: dict[str, str] = Field(default_factory=dict)
    output_source_methods: dict[str, str] = Field(default_factory=dict)
    retry: int = 0  # Retry counter — 0 for the first execution, N for the Nth retry
    max_retries: int = 0  # Maximum retries allowed (0 = no retries, single execution)
    outcome: Outcome | None = None
    measurements: list[Measurement] = Field(default_factory=list)
    started_at: datetime = Field(default_factory=_utcnow)
    ended_at: datetime | None = None
    message: str | None = None


class TestStep(BaseModel):
    """A test step containing test vectors.

    A step corresponds to a pytest test function. It may contain multiple
    test vectors if the test is parametrized or uses vector expansion.

    Hierarchy:
        TestRun
        └── TestStep (one per pytest test function)
            └── TestVector[] (one per param set, expanded from config)
                └── Measurement[] (values captured in that vector)
    """

    __test__ = False  # Prevent pytest collection

    id: UUID = Field(default_factory=uuid4)
    name: str
    step_path: str = ""
    description: str | None = None

    # What the step runs: ``step_type`` is "test", "action", "prompt" or "sequence";
    # ``step_target`` is the pytest node id (populated from pytest.Item when available).
    step_type: str | None = None
    # Which list of its sequence the step sat in: "setup", "main" or "cleanup"; None for a
    # plain pytest run.
    step_section: str | None = None
    step_target: str | None = None
    markers: str | None = None
    started_at: datetime = Field(default_factory=_utcnow)
    ended_at: datetime | None = None
    outcome: Outcome | None = None
    # 0-based outer (item) retry — 0 for the first attempt, N for the Nth
    # pytest-rerunfailures rerun of this step. Distinct from a vector's own
    # inner retry; the de-fuse keys each execution by both axes.
    retry: int = 0
    vectors: list[TestVector] = Field(default_factory=list)
    # Step-scope data: measurements/inputs/outputs latched when no vector is active.
    measurements: list[Measurement] = Field(default_factory=list)
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    message: str | None = None
    instrument_records: list[dict[str, Any]] | None = None

    # The pytest item that made this record, and the same again when the item loops over the
    # ``vectors`` fixture. Neither is stored.
    _item_id: str | None = PrivateAttr(default=None)
    _loop_item: str | None = PrivateAttr(default=None)

    @property
    def total_vectors(self) -> int:
        """Total number of test vectors."""
        return len(self.vectors) if self.vectors else 1

    @property
    def passed_vectors(self) -> int:
        """Number of passed test vectors."""
        return sum(1 for v in self.vectors if v.outcome == Outcome.PASSED)

    @property
    def failed_vectors(self) -> int:
        """Number of failed test vectors."""
        return sum(1 for v in self.vectors if v.outcome == Outcome.FAILED)


class CollectedItem(BaseModel):
    """One planned step: the run's plan holds one entry per step, stored before its sweeps expand.

    ``step_index`` is computed at collection time, pre-reorder for class-level sweeps: the
    position within the parent sequence (root for classless methods, or within the test
    class). Every sweep variant of the same function belongs to this one entry.

    * ``sweeps`` = the step's own sweep layers (``{name: [values]}``, outermost first) with
      ``{param:}`` resolved: the effective ``sweeps:``, the ``testerkit_sweeps`` and
      ``parametrize`` argument lists, and the sources of the ``vectors`` matrix.
    * ``outer_sweeps`` = the sweep layers of the groups the step runs inside (the sequence's
      own loop, a call's sweeps, a class-level sweep), outermost first. Each planned pass is
      one row of their product; its position is the pass's ``vector_outer_index``.
    * ``stdf_values`` = the values that count in an STDF test number, by name (Y328, Y345). A
      name from a fixture's ``params`` or ``pytest_generate_tests`` is always here, with the
      distinct numbers, texts and bools of this run's variants; a name that starts with ``_`` is
      left out. A swept name is here only when one of its values doesn't count (an object,
      bytes, a list that holds one), with the values that do; a swept name that isn't here
      counts in full.
    * ``vector_count_planned`` = number of vectors the step plans per pass.
    * ``skip_reason`` = why the step is skipped without running (a ``skip:`` in the sequence
      or profile, a skip mark in the test's code, or narrowed away at collection); the step's
      SKIPPED record is derived from this entry. A call entry whose steps are all skipped
      carries ``""``: SKIPPED with no message (each step carries its own reason, Y218 (91)),
      so test ``is not None``, never truthiness.

    A call step has its own entry (``step_type`` ``sequence``, ``step_target`` the called
    sequence's id); its ``sweeps`` are the call's own, and its group record is derived from it.
    """

    step_target: str
    markers: str | None = None
    # step_path: computed at collection time so that unrun items
    # carry the same hierarchical identifier as executed step events.
    step_path: str = ""
    step_index: int = 0
    step_type: str = "test"
    step_section: str | None = None
    vector_count_planned: int = 1
    sweeps: list[dict[str, Any]] = Field(default_factory=list)
    outer_sweeps: list[dict[str, Any]] = Field(default_factory=list)
    stdf_values: dict[str, list[Any]] = Field(default_factory=dict)
    skip_reason: str | None = None


class UUT(RefusesOldNames):
    """Device under test identification."""

    renamed_fields: ClassVar[Mapping[str, str]] = {
        "serial": "uut_serial_number",
        "part_number": "uut_part_number",
        "revision": "uut_revision",
        "lot_number": "uut_lot_number",
    }

    uut_serial_number: str
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None


def station_label(
    *,
    name: str | None = None,
    definition: str | None = None,
    serial_number: str | None = None,
) -> str:
    """What every list calls the station of a run, such as ``Power bench · BENCH-1`` (Y359).

    The station's name, else the name of its file; then its serial number. Empty without a
    station file: the computer's name is the hostname, never the station (Y408).
    """
    return " · ".join(part for part in (name or definition, serial_number) if part)


class RunSummary(RefusesOldNames):
    """Lightweight run header read from parquet index (no steps/measurements)."""

    renamed_fields: ClassVar[Mapping[str, str]] = {
        "test_run_id": "run_id",
        "operator": "operator_id",
    }

    run_id: str
    session_id: str | None = None
    # Optional to tolerate the pre-RunStarted-correlation in-flight row
    # (see ``_row_helpers.py``'s placeholder branch); persisted/correlated
    # rows always carry 0+.
    site_index: int | None = None
    site_name: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    part_definition: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_serial_number: str | None = None
    station_hostname: str | None = None
    fixture_definition: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    operator_id: str | None = None
    outcome: str | None = None
    total_measurements: int = 0
    total_steps: int = 0
    project_name: str | None = None
    file_path: str | None = None  # internal: parquet file location for fast measurement lookup

    @property
    def station_label(self) -> str:
        """What lists call the station (:func:`station_label`)."""
        return station_label(
            name=self.station_name,
            definition=self.station_definition,
            serial_number=self.station_serial_number,
        )


class TestRun(RefusesOldNames):
    """A complete test run with steps and measurements."""

    __test__ = False  # Prevent pytest collection
    renamed_fields: ClassVar[Mapping[str, str]] = {"id": "run_id", "profile": "profile_id"}

    run_id: UUID = Field(default_factory=uuid4)
    session_id: UUID = Field(default_factory=uuid4)  # Cross-store join key; set by logger
    started_at: datetime = Field(default_factory=_utcnow)
    ended_at: datetime | None = None

    # Execution lane — always present, 0-based, default 0. Stamped in
    # RunScope.__init__ from the resolved site ContextVars (see
    # execution._state.get_current_site_index/get_current_site_name)
    # so every identity-field reader (build_run_metadata, RunStarted)
    # sources it uniformly from TestRun instead of reaching into the
    # ContextVar directly.
    site_index: int = 0
    site_name: str | None = None

    # UUT identification
    uut: UUT
    uut_identity_source: str | None = None

    # Part traceability
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None

    # Station traceability — ``station_definition`` is None for bringup tier
    # runs (no station YAML on disk; tests use conftest-defined
    # instrument fixtures). ``station_hostname`` is always this computer's
    # name unless given, however the run is saved, so every run is
    # traceable to a machine.
    station_definition: str | None = None

    @field_validator("station_definition")
    @classmethod
    def _empty_definition_is_none(cls, value: str | None) -> str | None:
        return value or None

    station_name: str | None = None
    station_location: str | None = None
    station_hostname: str | None = Field(default_factory=socket.gethostname)
    # The station copy this run used (an asset record's serial, or the serial given for a
    # new copy) and the station's make and model.
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    # The station's local time at ``started_at``: minutes EAST of UTC (local = UTC + offset;
    # Los Angeles in summer is -420, Nepal +345) and the IANA zone name (a label only). The
    # offset decides the run's summary day; both None when not recorded (UTC day).
    station_utc_offset_minutes: int | None = Field(default=None, ge=-720, le=840)
    station_timezone: str | None = None

    # Machine identity — a random UUID4 assigned once per physical
    # controller (docs/_internal/explorations/paths-storage-and-dotfolder.md
    # §15), shared across every project checkout on the box. Distinct from
    # ``station_definition`` (the config-assigned test-station identity) and from
    # the OS/systemd machine-id. Stamped by ``RunScope`` from
    # ``get_or_create_machine_id()``.
    machine_id: str | None = None

    # SHA-256 of the run's run_config.yaml (the configuration files it used). ``None`` when no
    # manifest was written; additive on the run row, like ``machine_id``.
    config_hash: str | None = None
    run_config_uri: str | None = None

    # Fixture traceability: the definition, the copy's serial and the fixture's make and model.
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None

    # Phase / profile traceability
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None  # the sequence the run followed; None on a bare run
    profile_id: str | None = None  # active --test-profile name, if any
    # Resolved required_inputs at session start (serial_number, operator, etc.).
    # Each project declares the keys; the values come from CLI flags, env
    # vars, or operator prompts at the start of the run.
    session_inputs: dict[str, str] = Field(default_factory=dict)

    # Operator
    operator_id: str | None = None  # from --operator
    operator_name: str | None = None  # human-readable name

    # Code traceability
    git_commit: str | None = None
    git_branch: str | None = None
    git_remote: str | None = None
    project_name: str | None = None

    # Results
    outcome: Outcome | None = None
    # Why the run ended abnormally (operator Stop, Ctrl-C, a crash outside any step).
    message: str | None = None
    # Values of the run itself (not of a step): the run record's inputs and outputs.
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    steps: list[TestStep] = Field(default_factory=list)

    # Collected items (full list from pytest collection, before execution)
    collected_items: list[CollectedItem] = Field(default_factory=list)

    # Environment snapshot (stored in Parquet file-level metadata)
    environment_json: str | None = None


class _Curve(BaseModel):
    """A curve a test records. An argument it doesn't know is refused, not dropped."""

    @model_validator(mode="before")
    @classmethod
    def _refuse_unknown(cls, data: Any) -> Any:
        if isinstance(data, dict):
            unknown = [key for key in data if key not in cls.model_fields]
            if unknown:
                raise ValueError(
                    f"{cls.__name__} doesn't know {', '.join(map(repr, unknown))}. "
                    f"It takes {', '.join(cls.model_fields)}."
                )
        return data


class Waveform(_Curve):
    """Time-series waveform data with metadata.

    Uses compressed representation where the time axis is reconstructed
    from ``t0 + i * dt`` instead of storing paired timestamps.

    Attributes:
        t0: Absolute UTC timestamp of the first sample. ``None`` when
            the producer doesn't know the wall-clock time (e.g. a
            synthesized or hardware-trigger-relative capture). For
            scope captures where samples are relative to a trigger,
            store the trigger offset in ``attributes`` and set ``t0``
            to the trigger's absolute time.
        dt: Sample interval (seconds).
        Y: Sample values (voltage, current, etc.).
        unit: Unit of the samples. ``attributes={"unit": ...}`` sets it too.
        attributes: Metadata (channel, coupling, trigger
            offset, etc.). Renamed from ``attrs`` in build item 17 for
            cross-schema vocabulary consistency (matches
            FileArtifactMetadata.attributes and
            ChannelDescriptor.attributes).
    """

    t0: datetime | None = None
    dt: float
    Y: list[float]  # Sample values
    unit: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _one_unit(cls, data: Any) -> Any:
        if not isinstance(data, dict) or not isinstance(data.get("attributes"), dict):
            return data
        stated = data["attributes"].get("unit")
        if stated is None:
            return data
        if data.get("unit") not in (None, stated):
            raise ValueError(
                f"Waveform has two units, unit={data['unit']!r} and "
                f"attributes['unit']={stated!r}. Give one."
            )
        return {**data, "unit": stated}

    @property
    def num_samples(self) -> int:
        """Number of samples in the waveform."""
        return len(self.Y)

    @property
    def duration(self) -> float:
        """Total duration in seconds."""
        return self.num_samples * self.dt

    def time_axis(self) -> list[datetime]:
        """Reconstruct the absolute time axis: ``t0 + i * dt`` for each sample.

        Raises ``ValueError`` if ``t0`` is None — without an anchor,
        the absolute axis can't be reconstructed. Callers that only
        need relative time should compute ``[i * dt for i in
        range(num_samples)]`` directly.
        """
        if self.t0 is None:
            raise ValueError(
                "Waveform.time_axis() requires t0 to be set. "
                "For relative-only time, use [i * dt for i in range(num_samples)]."
            )
        return [self.t0 + timedelta(seconds=i * self.dt) for i in range(self.num_samples)]


class XYData(_Curve):
    """Paired x/y arrays for related-but-non-time-series data.

    For data the test author thinks of as one artifact rather than two
    parallel channels: IV curves, eye diagrams, S-parameter sweeps,
    optical spectra. Per the §4 manifestation rules, this is "Pattern
    B" — one discrete artifact per vector that routes to FileStore.

    ``observe(name, XYData(...))`` registers via the serializer
    registry (build item 12) and lands on disk as a single ``.npz``
    holding ``x``, ``y``, and any of the optional unit/name keys
    that were set. The MIME convention (build item 13) is
    ``application/x-numpy-npz``.

    Use parallel channels (`stream`) instead when the data is
    continuous over time and you want it live-subscribable — see §4
    Pattern A.

    Attributes:
        x: Independent-axis values.
        y: Dependent-axis values. Must have the same length as ``x``.
        x_unit: Optional unit for the x axis ("V", "Hz", "dBm").
        y_unit: Optional unit for the y axis.
        x_name: Optional human label for the x axis ("Bias voltage").
        y_name: Optional human label for the y axis.
    """

    x: list[float]
    y: list[float]
    x_unit: str | None = None
    y_unit: str | None = None
    x_name: str | None = None
    y_name: str | None = None
