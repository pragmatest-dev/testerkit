"""Tests for RunScope."""

from uuid import uuid4

import pytest

from testerkit.data.models import Measurement, Outcome, TestStep, TestVector
from testerkit.execution._state import (
    get_current_step,
    get_current_vector,
    push_current_step,
    push_current_vector,
    reset_current_step,
    reset_current_vector,
)
from testerkit.execution.run_scope import RunScope


class TestRunScope:
    """Tests for RunScope."""

    def test_init(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        assert logger.test_run.uut.uut_serial_number == "SN001"
        assert logger.test_run.station_definition == "station_001"
        assert logger.test_run.outcome is None

    def test_init_with_all_options(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
            operator_id="John Doe",
            test_phase="debug",
        )
        assert logger.test_run.operator_id == "John Doe"
        assert logger.test_run.test_phase == "debug"

    def test_start_step(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("measure_voltage", description="Signal 5V rail")

        assert len(logger.test_run.steps) == 1
        assert logger.test_run.steps[0].name == "measure_voltage"
        assert logger.test_run.steps[0].description == "Signal 5V rail"
        assert get_current_step() is not None

    def test_log_measurement(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("test_step")

        m = Measurement(name="voltage", value=5.0, outcome=Outcome.PASSED)
        logger.log_measurement(m)

        # Step-scope measurements land on step.measurements (no auto-created vector).
        step = get_current_step()
        assert step is not None
        assert step.vectors == []
        assert len(step.measurements) == 1
        assert step.measurements[0].name == "voltage"

    def test_log_measurement_auto_creates_step(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )

        m = Measurement(name="voltage", value=5.0, outcome=Outcome.PASSED)
        logger.log_measurement(m)

        assert len(logger.test_run.steps) == 1
        assert logger.test_run.steps[0].name == "voltage"

    def test_log_measurement_fail_propagates(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("test_step")

        m = Measurement(name="voltage", value=6.0, outcome=Outcome.FAILED)
        logger.log_measurement(m)

        step_1 = get_current_step()
        assert step_1 is not None
        assert step_1.outcome == Outcome.FAILED
        # Run outcome is computed at finalize() — retry-aware rollup
        # from steps + external accumulator. End the step first so the
        # rollup includes its outcome.
        logger.end_step()
        logger.finalize()
        assert logger.test_run.outcome == Outcome.FAILED

    def test_log_measurement_error_propagates(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("test_step")

        m = Measurement(name="voltage", value=None, outcome=Outcome.ERRORED)
        logger.log_measurement(m)

        step_2 = get_current_step()
        assert step_2 is not None
        assert step_2.outcome == Outcome.ERRORED
        logger.end_step()
        logger.finalize()
        assert logger.test_run.outcome == Outcome.ERRORED

    def test_error_overrides_fail(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("test_step")

        m1 = Measurement(name="current", value=6.0, outcome=Outcome.FAILED)
        m2 = Measurement(name="voltage", value=None, outcome=Outcome.ERRORED)
        logger.log_measurement(m1)
        logger.log_measurement(m2)

        # ERROR overrides FAIL — can't trust results from untrusted state
        step_3 = get_current_step()
        assert step_3 is not None
        assert step_3.outcome == Outcome.ERRORED
        logger.end_step()
        logger.finalize()
        assert logger.test_run.outcome == Outcome.ERRORED

    def test_end_step(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("test_step")
        logger.end_step()

        assert get_current_step() is None
        assert logger.test_run.steps[0].ended_at is not None

    def test_finalize(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("test_step")
        logger.end_step()

        test_run = logger.finalize()

        assert test_run.ended_at is not None
        assert test_run is logger.test_run

    def test_finalize_retry_aware_rollup(self):
        """A failing attempt followed by a passing retry stamps PASSED.

        Same step_target across two steps means pytest-rerunfailures /
        ``testerkit_retry`` reran the test. Final attempt wins — matches
        pytest-rerunfailures, STDF retest, Jenkins flaky-handler.
        """
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )

        # Attempt 1: ERRORED.
        logger.start_step(
            "test_glitch", step_type="test", step_target="tests/test_x.py::test_glitch"
        )
        m1 = Measurement(name="voltage", value=None, outcome=Outcome.ERRORED)
        logger.log_measurement(m1)
        logger.end_step()

        # Attempt 2 (same step_target): PASSED.
        logger.start_step(
            "test_glitch", step_type="test", step_target="tests/test_x.py::test_glitch"
        )
        m2 = Measurement(name="voltage", value=5.0, outcome=Outcome.PASSED)
        logger.log_measurement(m2)
        logger.end_step()

        # Both step records persist (visible for retest / flake analysis).
        assert len(logger.test_run.steps) == 2
        assert logger.test_run.steps[0].outcome == Outcome.ERRORED
        assert logger.test_run.steps[1].outcome == Outcome.PASSED

        # Run outcome reflects the FINAL attempt, not the worst attempt.
        logger.finalize()
        assert logger.test_run.outcome == Outcome.PASSED

    def test_multiple_steps(self):
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )

        logger.start_step("step1")
        m1 = Measurement(name="voltage", value=5.0, outcome=Outcome.PASSED)
        logger.log_measurement(m1)
        logger.end_step()

        logger.start_step("step2")
        m2 = Measurement(name="current", value=0.1, outcome=Outcome.PASSED)
        logger.log_measurement(m2)
        logger.end_step()

        assert len(logger.test_run.steps) == 2
        assert logger.test_run.steps[0].name == "step1"
        assert logger.test_run.steps[1].name == "step2"

    def test_start_step_sets_contextvars(self):
        """start_step() sets module-level contextvars."""
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        # Before start_step, contextvars should be None (default)
        assert get_current_step() is None

        logger.start_step("cv_step")
        assert get_current_step() is logger.test_run.steps[0]
        # A non-swept step pushes no vector; it carries its own data.
        assert get_current_vector() is None
        assert logger.test_run.steps[0].vectors == []

        logger.end_step()
        assert get_current_step() is None
        assert get_current_vector() is None

    def test_log_measurement_resolves_from_contextvar(self):
        """log_measurement() uses contextvar step when instance state is None."""
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        # Create a step externally and set via contextvar
        step = TestStep(name="external_step")
        logger.test_run.steps.append(step)
        vector = TestVector()
        step.vectors.append(vector)

        step_token = push_current_step(step)
        vector_token = push_current_vector(vector)
        try:
            m = Measurement(name="voltage", value=5.0, outcome=Outcome.PASSED)
            logger.log_measurement(m)

            assert len(vector.measurements) == 1
            assert vector.measurements[0].name == "voltage"
            assert step.outcome == Outcome.PASSED
        finally:
            reset_current_step(step_token)
            reset_current_vector(vector_token)

    def test_register_step(self):
        """register_step() adds step to test_run and returns index."""
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        step = TestStep(name="registered_step")
        idx = logger.register_step(step)

        assert idx == 0
        assert logger.test_run.steps[0] is step

        step2 = TestStep(name="registered_step_2")
        idx2 = logger.register_step(step2)
        assert idx2 == 1

    def test_log_measurement_no_double_append(self):
        """log_measurement() doesn't double-append if measurement already in step."""
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step("test_step")
        # Non-swept step has no auto-created vector.
        assert get_current_vector() is None

        step = get_current_step()
        assert step is not None
        m = Measurement(name="voltage", value=5.0, outcome=Outcome.PASSED)
        # Pre-append (simulating what harness.measure() does)
        step.measurements.append(m)
        # Now call log_measurement — should NOT double-append
        logger.log_measurement(m)

        assert len(step.measurements) == 1


class TestEventLogIntegration:
    """Tests for EventLog integration in RunScope."""

    def test_event_log_emits_events(self, tmp_path):
        """Logger emits StepStarted, MeasurementRecorded, StepEnded, RunEnded."""

        from testerkit.data.event_log import EventLog

        run_id = uuid4()
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
            run_id=run_id,
        )
        event_log = EventLog(tmp_path / "events", run_id)
        logger._event_log = event_log
        logger._session_id = uuid4()

        logger.start_step("step1")
        m = Measurement(name="voltage", value=5.0, outcome=Outcome.PASSED)
        logger.log_measurement(m)
        logger.end_step()
        logger.finalize()

        event_log.close()
        events = event_log.events()
        types = [e["event_type"] for e in events]
        assert types == [
            "step.started",
            "measurement.recorded",
            "step.ended",
            "run.ended",
        ]

    def test_measurement_event_is_normalized(self, tmp_path):
        """MeasurementRecorded should NOT contain run-level metadata."""

        from testerkit.data.event_log import EventLog

        run_id = uuid4()
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
            run_id=run_id,
        )
        event_log = EventLog(tmp_path / "events", run_id)
        logger._event_log = event_log
        logger._session_id = uuid4()

        logger.start_step("step1")
        logger.log_measurement(Measurement(name="v", value=3.3, outcome=Outcome.PASSED))
        logger.end_step()
        logger.finalize()

        event_log.close()
        events = event_log.events()
        for data in events:
            if data["event_type"] == "measurement.recorded":
                # These fields should NOT be on the normalized event
                assert "station_definition" not in data
                assert "uut_serial_number" not in data
                assert "instruments" not in data
                assert "vector_started_at" not in data
                assert "step_started_at" not in data
                # These should be present
                assert data["measurement_name"] == "v"
                assert data["value"] == 3.3
                assert data["step_name"] == "step1"
                break
        else:
            raise AssertionError("No test.measurement event found")

    def test_start_step_code_identity(self):
        """start_step() stores step type and target on TestStep."""
        logger = RunScope(
            uut_serial="SN001",
            station_definition="station_001",
        )
        logger.start_step(
            "test_5v_rail",
            step_type="test",
            step_target="tests/test_power.py::TestPower::test_5v_rail",
            markers="parametrize",
        )

        step = logger.test_run.steps[0]
        assert step.step_type == "test"
        assert step.step_target == "tests/test_power.py::TestPower::test_5v_rail"
        assert step.markers == "parametrize"


class TestFinalizeThatFails:
    def test_a_run_whose_finalize_fails_ends_as_aborted_never_better(self):
        class Log:
            def __init__(self):
                self.events = []

            def emit(self, event):
                if type(event).__name__ == "RunEnded" and not self.events:
                    self.events.append("first")
                    raise RuntimeError("the log broke while ending the run")
                self.events.append(event)

        logger = RunScope(uut_serial="SN001", station_definition="station_001")
        logger.event_log = Log()  # type: ignore[assignment]
        with pytest.raises(RuntimeError):
            logger.finalize()
        assert logger.test_run.outcome == Outcome.ABORTED
        assert logger.event_log.events[-1].outcome == "aborted"  # type: ignore[union-attr]
