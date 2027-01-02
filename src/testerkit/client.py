"""Python client for submitting test results to TesterKit.

This module provides a simple API for external tools (LabVIEW, TestStand,
custom scripts) to submit test results to the TesterKit data store.

Basic usage:

    from testerkit.client import TesterKitClient

    client = TesterKitClient()

    # Start a test run
    run = client.start_run(
        uut_serial_number="ABC123",
        station_definition="station_001",
    )

    # Add a test step with measurements
    with run.step("measure_5v_rail") as step:
        step.verify("rail_voltage", 5.02, unit="V", low=4.75, high=5.25)
        step.verify("rail_current", 0.150, unit="A", high=0.5)

    # Finish and save
    run.finish()

For parametrized tests (multiple vectors per step):

    with run.step("voltage_sweep") as step:
        for voltage in [3.3, 5.0, 12.0]:
            with step.vector(input_voltage=voltage) as vec:
                output = measure_output(voltage)
                vec.measure("output_voltage", output, unit="V")

The client automatically:
- Generates UUIDs for runs, steps, vectors
- Timestamps all events
- Judges ``verify`` against its limits; ``measure`` records without judging
- Saves to Parquet via the configured backend
"""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from testerkit.config_errors import ConfigError, warn
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import (
    UUT,
    Measurement,
    Outcome,
    RunSummary,
    TestRun,
    TestStep,
    TestVector,
    escalate_outcome,
)
from testerkit.data.run_store import announce_run_file
from testerkit.execution._git import get_git_info, get_project_name
from testerkit.execution.limits import check_limit_can_judge, refused_by_model
from testerkit.execution.phase_policy import DEVELOPMENT, unlisted_phase_line
from testerkit.execution.verify import exception_outcome, stated_reason
from testerkit.models.enums import Comparator
from testerkit.models.test_config import Limit
from testerkit.store import load_project_config
from testerkit.utils.renamed_keywords import renamed_keywords


def _to_float(value: float | int | str | None) -> float | None:
    """Convert a numeric value to float."""
    if value is None:
        return None
    if isinstance(value, float):
        return value
    return float(value)


def _build_measurement(
    name: str,
    value: float | int | None,
    *,
    unit: str | None,
    low: float | int | None,
    high: float | int | None,
    nominal: float | int | None,
    comparator: str,
    spec_ref: str | None,
) -> tuple[Measurement, ConfigError | None]:
    """Build a Measurement and evaluate its outcome.

    Shared by ``verify`` and ``measure`` of the step and vector builders so all record
    identical limit/outcome semantics: judged against limits when any are set (``ERRORED``
    with no value; nothing is raised, as for a missed limit), else ``DONE`` ("ran, no
    judgment" — matches ``logger.measure``).

    A limit that cannot judge (Y230) gives an ``ERRORED`` reading without it, and the error
    for the caller to raise once the reading is recorded.
    """
    refused = None
    code = comparator or Comparator.GELE
    stated = any(v is not None for v in (low, high, nominal)) or code != Comparator.GELE
    if stated and code in list(Comparator):  # an unknown one raises from check_limit
        what = f"the limit of verify({name!r}, ...)"
        try:
            limit = Limit(
                low=_to_float(low),
                high=_to_float(high),
                nominal=_to_float(nominal),
                comparator=Comparator(code),
            )
            check_limit_can_judge(limit, what)
        except ValidationError as exc:
            refused = refused_by_model(exc, what)
        except ConfigError as exc:
            refused = exc
    if refused is not None:
        low = high = nominal = None
    m = Measurement(
        name=name,
        value=_to_float(value),
        unit=unit,
        limit_low=_to_float(low),
        limit_high=_to_float(high),
        limit_nominal=_to_float(nominal),
        limit_comparator=None if refused is not None else comparator,
        spec_ref=spec_ref,
    )
    if refused is not None:
        m.outcome = Outcome.ERRORED
        return m, refused
    has_limits = m.limit_low is not None or m.limit_high is not None or m.limit_nominal is not None
    if has_limits:
        m.check_limit()  # no value is ERRORED (Y242): it cannot be judged
    elif m.value is not None:
        m.outcome = Outcome.DONE
    return m, None


def _refuse_limit(name: str, builder: str, keywords: dict[str, Any]) -> None:
    """``measure`` records without judging: a limit is an error that names ``verify``."""
    unknown = sorted(set(keywords) - {"low", "high", "nominal", "comparator", "limit"})
    if unknown:
        raise TypeError(f"measure() got an unexpected keyword argument {unknown[0]!r}")
    stated = [key for key, value in keywords.items() if value is not None]
    if stated:
        raise TypeError(
            f"measure({name!r}, ...) records without judging and takes no "
            f"{', '.join(stated)}; use {builder}.verify({name!r}, ...) to judge the value."
        )


def _record_exception(record: TestStep | TestVector, error: BaseException) -> None:
    """Put the exception that left a step or vector on it, as a pytest run does. A
    ``SystemExit`` terminates it like Ctrl-C, as in a ``connect`` block."""
    if isinstance(error, GeneratorExit):  # a generator being closed is no result
        return
    stopped = isinstance(error, KeyboardInterrupt | SystemExit)
    outcome = Outcome.TERMINATED if stopped else exception_outcome(error)
    record.outcome = escalate_outcome(record.outcome, outcome)
    if not stopped and record.message is None:  # a reason given before stays
        record.message = stated_reason(error)


class VectorBuilder:
    """Builder for a single test vector within a step.

    Use via `StepBuilder.vector()` context manager.
    """

    def __init__(self, step: "StepBuilder", params: dict[str, Any], index: int):
        self._step = step
        self._vector = TestVector(
            test_step_id=step._test_step.id,
            index=index,
            inputs=params,
        )

    def verify(
        self,
        name: str,
        value: float | int | None,
        *,
        unit: str | None = None,
        low: float | int | None = None,
        high: float | int | None = None,
        nominal: float | int | None = None,
        comparator: str = "GELE",
        spec_ref: str | None = None,
    ) -> Measurement:
        """Judge a value against its limit and record it. The program goes on when it fails.

        Args:
            name: Measurement name (e.g., "rail_voltage")
            value: Measured value
            unit: Unit of measurement (e.g., "V", "A", "ohm")
            low: Low limit (inclusive by default)
            high: High limit (inclusive by default)
            nominal: Nominal/expected value (for EQ/NE comparators)
            comparator: Limit comparison mode (default "GELE" = low <= value <= high)
                Options: EQ, NE, LT, LE, GT, GE, GELE, GELT, GTLE, GTLT
            spec_ref: Reference to specification (e.g., "SPEC-001")

        Returns:
            The created Measurement object with outcome evaluated.

        Raises:
            ConfigError: the limit cannot judge; the reading is recorded as errored first.
        """
        m, refused = _build_measurement(
            name,
            value,
            unit=unit,
            low=low,
            high=high,
            nominal=nominal,
            comparator=comparator,
            spec_ref=spec_ref,
        )
        self._vector.measurements.append(m)
        self._vector.outcome = escalate_outcome(self._vector.outcome, m.outcome)
        if refused is not None:
            raise refused
        return m

    def measure(
        self,
        name: str,
        value: float | int | None,
        *,
        unit: str | None = None,
        spec_ref: str | None = None,
        **limit: Any,
    ) -> Measurement:
        """Record a vector measurement without judging it: its outcome is ``done``.

        Args:
            name: Measurement name
            value: Measured value
            unit: Unit of measurement
            spec_ref: Specification reference

        Returns:
            The created Measurement object.

        Raises:
            TypeError: a limit was passed (use :meth:`verify`).
        """
        _refuse_limit(name, "vector", limit)
        m, _ = _build_measurement(
            name,
            value,
            unit=unit,
            low=None,
            high=None,
            nominal=None,
            comparator="GELE",
            spec_ref=spec_ref,
        )
        self._vector.measurements.append(m)
        self._vector.outcome = escalate_outcome(self._vector.outcome, m.outcome)
        return m

    def fail(self, message: str | None = None) -> None:
        """Mark this vector as failed."""
        self._vector.outcome = Outcome.FAILED
        if message:
            self._vector.message = message

    def skip(self, message: str | None = None) -> None:
        """Mark this vector as skipped."""
        self._vector.outcome = Outcome.SKIPPED
        if message:
            self._vector.message = message

    def _finish(self) -> TestVector:
        """Finalize the vector (called by context manager)."""
        self._vector.ended_at = datetime.now(UTC)
        return self._vector


class StepBuilder:
    """Builder for a test step.

    Use via `RunBuilder.step()` context manager.
    """

    def __init__(self, run: "RunBuilder", name: str, description: str | None = None):
        self._run = run
        self._test_step = TestStep(name=name, description=description)
        self._vector_index = 0
        self._open_vectors: list[VectorBuilder] = []

    @contextmanager
    def vector(self, **params: Any) -> Generator[VectorBuilder, None, None]:
        """Create a test vector with the given parameters.

        Use this for parametrized tests where you want to record
        which input values produced which measurements.

        Example:
            with step.vector(voltage=5.0, temperature=25) as vec:
                vec.measure("output", measured_value)
        """
        builder = VectorBuilder(self, params, self._vector_index)
        self._vector_index += 1
        self._open_vectors.append(builder)
        try:
            yield builder
        except BaseException as error:
            _record_exception(builder._vector, error)
            raise
        finally:
            if builder in self._open_vectors:  # else abort() already recorded it
                self._close_vector(builder)

    def _close_vector(self, builder: VectorBuilder) -> None:
        """Record an open vector on the step."""
        self._open_vectors.remove(builder)
        if builder._vector.outcome is None:  # nothing was judged
            builder._vector.outcome = Outcome.DONE
        self._test_step.vectors.append(builder._finish())
        self._test_step.outcome = escalate_outcome(self._test_step.outcome, builder._vector.outcome)

    def verify(
        self,
        name: str,
        value: float | int | None,
        *,
        unit: str | None = None,
        low: float | int | None = None,
        high: float | int | None = None,
        nominal: float | int | None = None,
        comparator: str = "GELE",
        spec_ref: str | None = None,
    ) -> Measurement:
        """Judge a value against its limit and record it on the step.

        The program goes on when it fails.

        For a non-swept step the measurement rides the step itself — matching
        the reshaped grain, where vectors exist only for sweeps and inner
        loops. Use ``step.vector(...)`` to record measurements against explicit
        sweep points instead.

        Args:
            name: Measurement name
            value: Measured value
            unit: Unit of measurement
            low: Low limit
            high: High limit
            nominal: Nominal value
            comparator: Comparison mode (default "GELE")
            spec_ref: Specification reference

        Returns:
            The created Measurement object.

        Raises:
            ConfigError: the limit cannot judge; the reading is recorded as errored first.
        """
        m, refused = _build_measurement(
            name,
            value,
            unit=unit,
            low=low,
            high=high,
            nominal=nominal,
            comparator=comparator,
            spec_ref=spec_ref,
        )
        self._test_step.measurements.append(m)
        self._test_step.outcome = escalate_outcome(self._test_step.outcome, m.outcome)
        if refused is not None:
            raise refused
        return m

    def measure(
        self,
        name: str,
        value: float | int | None,
        *,
        unit: str | None = None,
        spec_ref: str | None = None,
        **limit: Any,
    ) -> Measurement:
        """Record a step-scope measurement without judging it: its outcome is ``done``.

        Args:
            name: Measurement name
            value: Measured value
            unit: Unit of measurement
            spec_ref: Specification reference

        Returns:
            The created Measurement object.

        Raises:
            TypeError: a limit was passed (use :meth:`verify`).
        """
        _refuse_limit(name, "step", limit)
        m, _ = _build_measurement(
            name,
            value,
            unit=unit,
            low=None,
            high=None,
            nominal=None,
            comparator="GELE",
            spec_ref=spec_ref,
        )
        self._test_step.measurements.append(m)
        self._test_step.outcome = escalate_outcome(self._test_step.outcome, m.outcome)
        return m

    def fail(self, message: str | None = None) -> None:
        """Mark this step as failed."""
        self._test_step.outcome = Outcome.FAILED
        if message:
            self._test_step.message = message

    def skip(self, message: str | None = None) -> None:
        """Mark this step as skipped."""
        self._test_step.outcome = Outcome.SKIPPED
        if message:
            self._test_step.message = message

    def _finish(self) -> TestStep:
        """Finalize the step (called by context manager)."""
        self._test_step.ended_at = datetime.now(UTC)
        return self._test_step


def _warn_on_unknown_phase(test_phase: str) -> None:
    """Results arriving from elsewhere are never refused: a phase name the project does not
    list under ``phases:`` is kept as sent, with a warning. So is a broken
    ``testerkit.yaml``."""
    try:
        line = unlisted_phase_line(test_phase, load_project_config())
    except ConfigError as exc:
        line = str(exc)
    if line:
        warn(line, stacklevel=3)


_OLD_RUN_KEYWORDS = {"uut_serial": "uut_serial_number", "operator": "operator_id"}


class RunBuilder:
    """Builder for a test run.

    Use via `TesterKitClient.start_run()`.
    """

    @renamed_keywords(_OLD_RUN_KEYWORDS)
    def __init__(
        self,
        client: "TesterKitClient",
        uut_serial_number: str,
        station_definition: str,
        *,
        uut_part_number: str | None = None,
        uut_revision: str | None = None,
        uut_lot_number: str | None = None,
        operator_id: str | None = None,
        test_phase: str | None = None,
    ):
        self._client = client
        test_phase = test_phase or DEVELOPMENT
        _warn_on_unknown_phase(test_phase)
        git = get_git_info()
        self._test_run = TestRun(
            uut=UUT(
                uut_serial_number=uut_serial_number.strip(),  # only spaces is no serial
                uut_part_number=uut_part_number,
                uut_revision=uut_revision,
                uut_lot_number=uut_lot_number,
            ),
            station_definition=station_definition,
            operator_id=operator_id,
            test_phase=test_phase,
            # As a pytest run records them (``RunScope``): of the project and repository
            # this script runs in.
            project_name=get_project_name(),
            git_commit=git.commit,
            git_branch=git.branch,
            git_remote=git.remote,
        )
        self._open_steps: list[StepBuilder] = []

    @property
    def id(self) -> UUID:
        """The test run ID."""
        return self._test_run.run_id

    @contextmanager
    def step(self, name: str, description: str | None = None) -> Generator[StepBuilder, None, None]:
        """Create a test step.

        Example:
            with run.step("measure_voltages", "Signal all power rails") as step:
                step.verify("5v_rail", 5.02, unit="V", low=4.75, high=5.25)
        """
        builder = StepBuilder(self, name, description)
        self._open_steps.append(builder)
        try:
            yield builder
        except BaseException as error:
            _record_exception(builder._test_step, error)
            raise
        finally:
            if builder in self._open_steps:  # else abort() already recorded it
                self._close_step(builder)

    def _close_step(self, builder: StepBuilder) -> None:
        """Record an open step on the run."""
        self._open_steps.remove(builder)
        if builder._test_step.outcome is None:  # nothing was judged
            builder._test_step.outcome = Outcome.DONE
        self._test_run.steps.append(builder._finish())
        # External-client API: run outcome stamps eagerly via the
        # canonical severity ladder. The pytest plugin path uses
        # retry-aware computation at ``logger.finalize()`` (see
        # ``retry_aware_rollup``); this client has no equivalent
        # finalize hook and no notion of retry, so monotonic
        # escalation is the right shape here.
        self._test_run.outcome = escalate_outcome(
            self._test_run.outcome, builder._test_step.outcome
        )

    def finish(self) -> TestRun:
        """Finalize and save the test run.

        A step or vector still open is recorded with what it has so far.

        Returns:
            The completed TestRun object.
        """
        self._close_open()
        self._test_run.ended_at = datetime.now(UTC)
        if self._test_run.outcome is None:  # a run without steps
            self._test_run.outcome = Outcome.DONE
        backend = self._client._backend
        announce_run_file(backend.data_dir, backend.save_test_run(self._test_run))
        return self._test_run

    def _close_open(self, outcome: Outcome | None = None) -> None:
        """Record every open step and vector, as *outcome* when given."""
        for step in reversed(self._open_steps.copy()):
            for vector in step._open_vectors.copy():
                vector._vector.outcome = outcome or vector._vector.outcome
                step._close_vector(vector)
            step._test_step.outcome = outcome or step._test_step.outcome
            self._close_step(step)

    def abort(self, message: str | None = None) -> TestRun:
        """Save the test run as aborted, with what it recorded so far.

        A step or vector still open is recorded as aborted too.

        Args:
            message: Why the run was aborted; recorded as the run's message.

        Returns:
            The saved TestRun object.
        """
        self._close_open(Outcome.ABORTED)
        self._test_run.outcome = Outcome.ABORTED
        self._test_run.message = message
        return self.finish()


class TesterKitClient:
    """Client for submitting test results to TesterKit.

    Example:
        client = TesterKitClient()

        run = client.start_run(
            uut_serial_number="SN12345",
            station_definition="bench_1",
        )

        with run.step("voltage_check") as step:
            step.verify("vcc", 3.31, unit="V", low=3.0, high=3.6)

        run.finish()
    """

    # Name starts with "Test" → tell pytest this is not a test class to collect.
    __test__ = False

    def __init__(self, data_dir: str | Path | None = None):
        """Initialize the client.

        Args:
            data_dir: Directory for Parquet result files. Defaults to the
                project's resolved data dir (``testerkit.yaml`` ``data_dir:`` →
                ``TESTERKIT_HOME`` → platform default) — the same store every
                TesterKit runner writes to. Pass a path to override.
        """
        self._backend = ParquetBackend(data_dir=resolve_data_dir(data_dir))

    @renamed_keywords({"station_id": "station_definition", **_OLD_RUN_KEYWORDS})
    def start_run(
        self,
        uut_serial_number: str,
        station_definition: str,
        *,
        uut_part_number: str | None = None,
        uut_revision: str | None = None,
        uut_lot_number: str | None = None,
        operator_id: str | None = None,
        test_phase: str | None = None,
    ) -> RunBuilder:
        """Start a new test run.

        Args:
            uut_serial_number: Device under test serial number.
            station_definition: The station definition the run used (the
                ``station_definition`` column).
            uut_part_number: Optional UUT part number.
            uut_revision: Optional UUT revision.
            uut_lot_number: Optional UUT lot/batch number.
            operator_id: Optional operator name/ID.
            test_phase: Test phase (e.g. "production", "characterization").

        Returns:
            A RunBuilder for adding steps and measurements.

        Raises:
            TypeError: ``station_id``, ``uut_serial`` or ``operator`` was passed (use
                ``station_definition``, ``uut_serial_number``, ``operator_id``).
        """
        return RunBuilder(
            self,
            uut_serial_number=uut_serial_number,
            station_definition=station_definition,
            uut_part_number=uut_part_number,
            uut_revision=uut_revision,
            uut_lot_number=uut_lot_number,
            operator_id=operator_id,
            test_phase=test_phase,
        )

    def list_runs(self, limit: int = 50) -> list[RunSummary]:
        """List recent test runs.

        Args:
            limit: Maximum number of runs to return.

        Returns:
            List of test run records.
        """
        return self._backend.list_runs(limit=limit)

    def get_run(self, run_id: str) -> RunSummary | None:
        """Get a test run by ID.

        Args:
            run_id: Test run ID, or a start of it that only one run has.

        Returns:
            Test run record or None if not found.
        """
        return self._backend.get_run(run_id)

    def get_measurements(self, run_id: str) -> list[dict]:
        """Get measurements for a test run.

        Args:
            run_id: Test run ID, or a start of it that only one run has.

        Returns:
            List of measurement records.
        """
        return self._backend.get_measurements(run_id)
