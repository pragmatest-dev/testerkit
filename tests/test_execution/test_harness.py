"""Tests for TestHarness class."""

from asyncio import CancelledError
from contextvars import Context as Context_
from typing import cast

import pyarrow.parquet as pq
import pytest

from testerkit.data.event_log import EventLog
from testerkit.data.models import Outcome, TestVector
from testerkit.execution.harness import Context, TestHarness
from testerkit.execution.step_timeout import StepTimeout
from testerkit.execution.vectors import Vector
from testerkit.models.test_config import Limit, RetryConfig


# Fake instrument classes for testing Mock factory
class FakeDMM:
    """Fake DMM for testing."""

    def __init__(self, resource: str = ""):
        self.resource = resource

    def connect(self):
        pass

    def disconnect(self):
        pass

    def measure_voltage(self) -> float:
        return 0.0

    def query(self, cmd: str) -> str:
        return ""


class FakePSU:
    """Fake PSU for testing."""

    def __init__(self, resource: str = ""):
        self.resource = resource

    def connect(self):
        pass

    def disconnect(self):
        pass

    def measure_current(self) -> float:
        return 0.0


class TestHarnessInit:
    """Tests for TestHarness initialization."""

    def test_basic_init(self):
        harness = TestHarness()
        assert len(harness.vectors) == 1  # Single empty vector
        assert harness.vectors[0].params() == {}

    def test_init_with_explicit_vectors(self):
        config = {"vectors": [{"voltage": 3.3}, {"voltage": 5.0}, {"voltage": 12.0}]}
        harness = TestHarness(config=config)
        assert len(harness.vectors) == 3
        assert harness.vectors[0]["voltage"] == 3.3

    def test_init_with_part_expansion(self):
        config = {
            "vectors": {
                "expand": "product",
                "voltage": [3.3, 5.0],
                "current": [0.1, 0.5],
            }
        }
        harness = TestHarness(config=config)
        assert len(harness.vectors) == 4

    def test_init_with_retry_config(self):
        config = {"retry": {"max_retries": 2, "delay_seconds": 0.5}}
        harness = TestHarness(config=config)
        assert harness.retry_config.max_retries == 2
        assert harness.retry_config.delay_seconds == 0.5

    def test_init_with_retry_override(self):
        config = {"retry": {"max_retries": 2}}
        override = RetryConfig(max_retries=4, delay_seconds=1.0)
        harness = TestHarness(config=config, retry=override)
        assert harness.retry_config.max_retries == 4

    def test_init_with_limits(self):
        config = {"limits": {"voltage": {"low": 3.0, "high": 3.6, "unit": "V"}}}
        harness = TestHarness(config=config)
        assert "voltage" in harness._limits


class TestHarnessMeasure:
    """Tests for TestHarness.measure method."""

    def test_measure_basic(self):
        harness = TestHarness()
        with harness.step():
            with harness.run_vector(Vector(voltage=3.3, _index=0)):
                m = harness.measure("output", 3.28)
                assert m.name == "output"
                assert m.value == 3.28
                # No limit → DONE (recorder semantic).
                assert m.outcome == Outcome.DONE

    def test_measure_with_explicit_limit(self):
        harness = TestHarness()
        limit = Limit(low=3.0, high=3.6, unit="V")

        with harness.step():
            with harness.run_vector(Vector(_index=0)):
                m = harness.measure("voltage", 3.3, limit=limit)
                assert m.limit_low == 3.0
                assert m.limit_high == 3.6
                assert m.unit == "V"
                assert m.outcome == Outcome.PASSED

    def test_measure_fail_updates_vector_outcome(self):
        harness = TestHarness()
        limit = Limit(low=3.0, high=3.6, unit="V")

        with harness.step():
            with harness.run_vector(Vector(_index=0)) as tv:
                harness.measure("voltage", 4.0, limit=limit)  # Out of range

        assert tv.outcome == Outcome.FAILED

    def test_measure_error_updates_vector_outcome_no_logger(self):
        """Without a logger, harness updates vector outcome on ERROR."""
        harness = TestHarness()
        limit = Limit(low=3.0, high=3.6, unit="V")

        with harness.step():
            with harness.run_vector(Vector(_index=0)) as tv:
                # value=None with limits → ERROR via check_limit()
                harness.measure("voltage", None, limit=limit)

        assert tv.outcome == Outcome.ERRORED

    def test_measure_error_overrides_fail_no_logger(self):
        """Without a logger, ERROR overrides FAIL — can't trust untrusted state."""
        harness = TestHarness()
        limit = Limit(low=3.0, high=3.6, unit="V")

        with harness.step():
            with harness.run_vector(Vector(_index=0)) as tv:
                harness.measure("voltage_bad", 4.0, limit=limit)  # FAIL
                assert tv.outcome == Outcome.FAILED
                harness.measure("voltage_err", None, limit=limit)  # ERROR
                assert tv.outcome == Outcome.ERRORED

        assert tv.outcome == Outcome.ERRORED

    def test_measure_from_config_limits(self):
        config = {"limits": {"voltage": {"low": 3.0, "high": 3.6, "unit": "V"}}}
        harness = TestHarness(config=config)

        with harness.step():
            with harness.run_vector(Vector(_index=0)):
                m = harness.measure("voltage", 3.3)
                assert m.limit_low == 3.0
                assert m.outcome == Outcome.PASSED

    def test_measure_no_limit_records_done(self):
        """No limit configured → DONE (recorder semantic, not auto-PASSED)."""
        harness = TestHarness()
        with harness.step():
            with harness.run_vector(Vector(_index=0)):
                m = harness.measure("voltage", 999.0)  # Any value
                assert m.outcome == Outcome.DONE


class TestHarnessRunVector:
    """Tests for TestHarness.run_vector context manager."""

    def test_run_vector_creates_test_vector(self):
        harness = TestHarness()
        vector = Vector(voltage=3.3, current=0.1, _index=0)

        with harness.step():
            with harness.run_vector(vector) as tv:
                assert isinstance(tv, TestVector)
                assert tv.params == {"voltage": 3.3, "current": 0.1}
                assert tv.index == 0

    def test_run_vector_sets_timing(self):
        harness = TestHarness()
        vector = Vector(_index=0)

        with harness.step():
            with harness.run_vector(vector) as tv:
                assert tv.started_at is not None
                assert tv.ended_at is None

        assert tv.ended_at is not None

    def test_run_vector_handles_exception(self):
        harness = TestHarness()
        vector = Vector(_index=0)

        captured_tv = None
        with harness.step():
            with pytest.raises(ValueError):
                with harness.run_vector(vector) as tv:
                    captured_tv = tv
                    raise ValueError("Test error")

        assert captured_tv is not None
        assert captured_tv.outcome == Outcome.ERRORED
        assert captured_tv.message == "ValueError: Test error"

    def test_run_vector_added_to_step(self):
        harness = TestHarness()

        with harness.step() as step:
            with harness.run_vector(Vector(_index=0)):
                pass
            with harness.run_vector(Vector(_index=1)):
                pass

        assert len(step.vectors) == 2


class TestHarnessRunWithRetry:
    """Tests for TestHarness.run_with_retry method."""

    def test_retry_on_failure(self):
        config = {
            "retry": {"max_retries": 2, "delay_seconds": 0},
            "limits": {"voltage": {"low": 3.0, "high": 4.0}},
        }
        harness = TestHarness(config=config)

        call_count = 0

        def test_fn(vector):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("Fail")
            harness.measure("voltage", 3.3)

        with harness.step():
            tv = harness.run_with_retry(Vector(_index=0), test_fn)

        assert call_count == 3
        assert tv.retry == 2  # 0-based: third execution = retry 2
        assert tv.outcome == Outcome.PASSED

    @pytest.mark.parametrize("then_assert", [False, True])
    def test_an_empty_reading_breaks_the_attempt(self, then_assert):
        config = {
            "retry": {"max_retries": 1, "delay_seconds": 0, "when": "errored"},
            "limits": {"voltage": {"low": 3.0, "high": 4.0}},
        }
        harness = TestHarness(config=config)
        changed = []

        def test_fn(vector):
            changed.append(harness.context.changed("temp"))
            if len(changed) == 1:
                harness.measure("voltage", None)
                assert not then_assert, "no"

        with harness.step():
            tv = harness.run_with_retry(Vector(_index=0, temp=85), test_fn)

        assert (tv.retry, changed) == (1, [True, True])

    def test_no_retry_on_pass(self):
        config = {
            "retry": {"max_retries": 2, "delay_seconds": 0},
            "limits": {"voltage": {"low": 3.0, "high": 4.0}},
        }
        harness = TestHarness(config=config)

        call_count = 0

        def test_fn(vector):
            nonlocal call_count
            call_count += 1
            harness.measure("voltage", 3.3)

        with harness.step():
            tv = harness.run_with_retry(Vector(_index=0), test_fn)

        assert call_count == 1
        assert tv.retry == 0  # 0-based: first (and only) execution = retry 0
        assert tv.outcome == Outcome.PASSED

    def test_retry_exhausted_returns_fail(self):
        config = {"retry": {"max_retries": 1, "delay_seconds": 0}}
        harness = TestHarness(config=config)

        def test_fn(vector):
            raise ValueError("Always fail")

        with harness.step():
            tv = harness.run_with_retry(Vector(_index=0), test_fn)

        assert tv.retry == 1  # 0-based: second execution exhausted = retry 1
        assert tv.outcome == Outcome.ERRORED

    def test_retry_with_generator(self):
        """Test that yield pattern works with retry."""
        config = {"retry": {"max_retries": 1, "delay_seconds": 0}}
        harness = TestHarness(config=config)

        def test_fn(vector):
            yield "voltage", 3.3
            yield "current", 0.1

        with harness.step():
            tv = harness.run_with_retry(Vector(_index=0), test_fn)

        assert len(tv.measurements) == 2
        assert tv.measurements[0].name == "voltage"
        assert tv.measurements[1].name == "current"


class TestHarnessStep:
    """Tests for TestHarness.step context manager."""

    def test_step_basic(self):
        harness = TestHarness()

        with harness.step(name="test_voltage") as step:
            assert step.name == "test_voltage"
            assert step.started_at is not None

        assert step.ended_at is not None

    def test_step_computes_outcome(self):
        harness = TestHarness()
        limit = Limit(low=3.0, high=3.6, unit="V")

        with harness.step() as step:
            with harness.run_vector(Vector(_index=0)):
                harness.measure("voltage", 4.0, limit=limit)  # Fail

        assert step.outcome == Outcome.FAILED

    def test_step_outcome_ignores_earlier_failed_retry_attempts(self):
        """A vector that fails then passes on retry must not drag the step
        to FAILED.

        Regression test: ``run_with_retry`` appends one ``TestVector`` per
        retry attempt at the same index onto ``step.vectors``. Naively
        escalating over every attempt (rather than each point's FINAL
        attempt) let an earlier FAILED attempt outrank the eventual PASSED
        verdict.
        """
        config = {"retry": {"max_retries": 1, "delay_seconds": 0}}
        harness = TestHarness(config=config)
        limit = Limit(low=3.0, high=3.6, unit="V")

        call_count = 0

        def test_fn(vector):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                harness.measure("voltage", 4.0, limit=limit)  # Fail
            else:
                harness.measure("voltage", 3.3, limit=limit)  # Pass

        with harness.step() as step:
            tv = harness.run_with_retry(Vector(_index=0), test_fn)

        assert call_count == 2
        assert len(step.vectors) == 2  # both attempts recorded
        assert tv.outcome == Outcome.PASSED
        assert step.outcome == Outcome.PASSED


@pytest.mark.parametrize("scoped", [True, False])
@pytest.mark.parametrize(
    ("second_reading", "expected"), [(3.3, Outcome.PASSED), (5.0, Outcome.FAILED)]
)
def test_the_last_attempt_of_a_vector_decides_the_step_and_the_run(
    scoped, second_reading, expected
):
    def check():
        from testerkit.execution.run_scope import RunScope

        readings = iter([5.0, second_reading])
        scope = RunScope("SN1", "bench", test_phase="development") if scoped else None
        config = {
            "vectors": [{"a": 1}],
            "limits": {"v": {"low": 3.2, "high": 3.4}},
            "retry": {"max_retries": 1},
        }
        harness = TestHarness(config, logger=scope)

        step = harness.run_all(lambda vector: {"v": next(readings)}, step_name="rail")

        assert [v.outcome for v in step.vectors] == [Outcome.FAILED, expected]
        assert step.outcome == expected
        if scope is not None:
            assert scope.finalize().outcome == expected

    Context_().run(check)  # this suite's run and step must not be current


def _attempts(*readings):
    """A test function that takes the next reading, or raises it, at each attempt."""
    left = iter(readings)

    def test_fn(vector):
        reading = next(left)
        if isinstance(reading, tuple):  # a reading, then an exception
            yield "v", reading[0]
            raise reading[1]
        if isinstance(reading, BaseException):
            raise reading
        yield "v", reading

    return test_fn


@pytest.mark.parametrize("scoped", [True, False])
@pytest.mark.parametrize(
    ("loops", "readings", "harness_step"),
    [
        (1, (5.0, RuntimeError("meter")), False),
        (2, (5.0, RuntimeError("meter"), 3.3), True),
        (1, (5.0, (3.3, KeyboardInterrupt())), True),
        (2, (5.0, 5.0, 3.3), True),
    ],
    ids=["step-not-the-harness's", "later-loop-after-error", "interrupted-retry", "two-loops"],
)
def test_a_retry_never_turns_a_failure_into_a_pass(scoped, loops, readings, harness_step):
    def check():
        from testerkit.execution._state import get_current_step, set_current_run_scope
        from testerkit.execution.run_scope import RunScope

        scope = RunScope("SN1", "bench", test_phase="development") if scoped else None
        config = {
            "vectors": [{"a": 1}],
            "limits": {"v": {"low": 3.2, "high": 3.4}},
            "retry": {"max_retries": 1},
        }
        harness = TestHarness(config, logger=scope)
        test_fn = _attempts(*readings)
        seen = []

        def run_loops():
            for _ in range(loops):
                harness.run_with_retry(harness.vectors[0], test_fn)

        def run():
            if harness_step:
                with harness.step() as step:
                    seen.append(step)
                    run_loops()
            elif scope is not None:  # a step the run opened, not the harness
                set_current_run_scope(scope)
                scope.start_step("outer")
                seen.append(get_current_step())
                run_loops()
                scope.end_step()
                set_current_run_scope(None)
            else:
                run_loops()

        if any(isinstance(r, tuple) for r in readings):
            with pytest.raises(KeyboardInterrupt):
                run()
        else:
            run()

        broke = (Outcome.FAILED, Outcome.ERRORED, Outcome.TERMINATED)
        for step in seen:
            assert step.outcome in broke
        if scope is not None:
            assert scope.finalize().outcome in broke

    Context_().run(check)


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (KeyboardInterrupt(), Outcome.TERMINATED),
        (SystemExit(1), Outcome.TERMINATED),
        (StepTimeout("too slow"), Outcome.ERRORED),
        (pytest.fail.Exception("smoke"), Outcome.FAILED),
        (CancelledError(), Outcome.ERRORED),
    ],
)
def test_what_is_no_exception_still_marks_the_vector_it_stops(error, outcome):
    def check():
        from testerkit.execution.run_scope import RunScope

        scope = RunScope("SN1", "bench", test_phase="development")
        harness = TestHarness({"limits": {"v": {"low": 3.2, "high": 3.4}}}, logger=scope)

        with pytest.raises(type(error)), harness.step() as step:
            with harness.run_vector(harness.vectors[0]) as vector:
                harness.measure("v", 3.3)
                raise error

        ended = (vector.outcome, step.outcome, scope.finalize().outcome)  # pyright: ignore[reportPossiblyUnboundVariable]
        assert ended == (outcome,) * 3

    Context_().run(check)


@pytest.mark.parametrize(
    ("error", "outcome", "message"),
    [
        (RuntimeError("no answer"), Outcome.ERRORED, "RuntimeError: no answer"),
        (AssertionError("wrong"), Outcome.FAILED, "wrong"),
        (KeyboardInterrupt(), Outcome.TERMINATED, "KeyboardInterrupt"),
        (SystemExit(1), Outcome.TERMINATED, "SystemExit: 1"),
        (StepTimeout("too slow"), Outcome.ERRORED, "too slow"),
        (CancelledError(), Outcome.ERRORED, "CancelledError"),
        (pytest.skip.Exception("not available"), Outcome.SKIPPED, "not available"),
        (pytest.fail.Exception("smoke"), Outcome.FAILED, "Failed: smoke"),
    ],
)
def test_step_exception_outside_vector_is_recorded(error, outcome, message):
    def check():
        from testerkit.execution._state import get_current_step
        from testerkit.execution.run_scope import RunScope

        scope = RunScope("SN1", "bench", test_phase="development")
        harness = TestHarness(logger=scope)
        with pytest.raises(type(error)) as raised, harness.step("s") as step:
            raise error
        assert raised.value is error
        assert step.ended_at is not None
        assert step.outcome == outcome
        assert step.message == message
        assert get_current_step() is None
        assert scope.finalize().outcome == outcome

    Context_().run(check)


@pytest.mark.parametrize("mark_aborted", [False, True])
def test_step_error_after_vector_survives_saving(tmp_path, mark_aborted):
    def check():
        from testerkit.data.backends.parquet import ParquetBackend
        from testerkit.data.events import StepEnded
        from testerkit.execution.run_scope import RunScope

        scope = RunScope("SN1", "bench", test_phase="development")
        events = []
        log = type("Log", (), {"emit": lambda self, event: events.append(event)})()
        scope.event_log = cast("EventLog", log)
        harness = TestHarness({"limits": {"v": {"low": 3.2, "high": 3.4}}}, logger=scope)
        vector = None
        with pytest.raises(RuntimeError, match="no answer"), harness.step("s") as step:
            with harness.run_vector(harness.vectors[0]) as vector:
                harness.measure("v", 3.3)
            raise RuntimeError("no answer")
        assert vector is not None
        assert vector.outcome == Outcome.PASSED
        assert step.outcome == Outcome.ERRORED
        assert step.message == "RuntimeError: no answer"
        (ended,) = [event for event in events if isinstance(event, StepEnded)]
        assert (ended.outcome, ended.message) == ("errored", "RuntimeError: no answer")
        if mark_aborted:
            scope.record_external_outcome(Outcome.ABORTED)
        run = scope.finalize()
        backend = ParquetBackend(data_dir=tmp_path)
        rows = pq.read_table(backend.save_test_run(run)).to_pylist()
        saved = {row["record_type"]: row for row in rows}
        assert saved["step"]["step_outcome"] == "errored"
        assert saved["run"]["run_outcome"] == ("aborted" if mark_aborted else "errored")

    Context_().run(check)


class TestHarnessRunAll:
    """Tests for TestHarness.run_all method."""

    def test_run_all_basic(self):
        config = {"vectors": [{"voltage": 3.3}, {"voltage": 5.0}]}
        harness = TestHarness(config=config)

        def test_fn(vector):
            return vector["voltage"]

        step = harness.run_all(test_fn, step_name="test_sweep")

        assert step.name == "test_sweep"
        assert len(step.vectors) == 2
        assert step.vectors[0].measurements[0].value == 3.3
        assert step.vectors[1].measurements[0].value == 5.0

    def test_run_all_with_generator(self):
        config = {"vectors": [{"voltage": 3.3}]}
        harness = TestHarness(config=config)

        def test_fn(vector):
            yield "voltage", vector["voltage"]
            yield "current", 0.1

        step = harness.run_all(test_fn)

        assert len(step.vectors[0].measurements) == 2


class TestHarnessMockConfiguration:
    """Tests for TestHarness mock configuration per vector."""

    def test_configure_mocks_calls_set_mock_value(self):
        """Test that _configure_mocks calls set_mock_value on instruments."""
        from testerkit.instruments.mocks import Mock

        dmm = Mock(FakeDMM)
        psu = Mock(FakePSU)
        instruments = {"dmm": dmm, "psu": psu}

        harness = TestHarness(instruments=instruments, mock_instruments=True)
        harness._configure_mocks({"dmm.measure_voltage": 3.3, "psu.measure_current": 0.5})

        assert float(dmm.measure_voltage()) == 3.3
        assert float(psu.measure_current()) == 0.5

    def test_run_vector_configures_mocks_when_simulating(self):
        """Test that run_vector applies _mock config from vector."""
        from testerkit.instruments.mocks import Mock

        dmm = Mock(FakeDMM)
        instruments = {"dmm": dmm}

        config = {
            "vectors": [
                {"vin": 5.0, "_mocks": {"dmm.measure_voltage": 3.3}},
            ]
        }
        harness = TestHarness(config=config, instruments=instruments, mock_instruments=True)

        with harness.step():
            with harness.run_vector(harness.vectors[0]):
                assert float(dmm.measure_voltage()) == 3.3

    def test_per_vector_mock_config(self):
        """Test that each vector gets its own mock values."""
        from testerkit.instruments.mocks import Mock

        dmm = Mock(FakeDMM)
        instruments = {"dmm": dmm}

        config = {
            "vectors": [
                {"load": 0.1, "_mocks": {"dmm.measure_voltage": 3.32}},
                {"load": 0.5, "_mocks": {"dmm.measure_voltage": 3.30}},
                {"load": 0.8, "_mocks": {"dmm.measure_voltage": 3.28}},
            ]
        }
        harness = TestHarness(config=config, instruments=instruments, mock_instruments=True)

        measurements = []
        with harness.step():
            for vector in harness.vectors:
                with harness.run_vector(vector):
                    measurements.append(float(dmm.measure_voltage()))

        assert measurements == [3.32, 3.30, 3.28]

    def test_test_level_mock_fallback(self):
        """Test that test-level _mock is used when vector has none."""
        from testerkit.instruments.mocks import Mock

        dmm = Mock(FakeDMM)
        instruments = {"dmm": dmm}

        config = {
            "vectors": [{"vin": 5.0}],
            "mocks": {"dmm.measure_voltage": 3.3},  # Test-level mock
        }
        harness = TestHarness(config=config, instruments=instruments, mock_instruments=True)

        with harness.step():
            with harness.run_vector(harness.vectors[0]):
                assert float(dmm.measure_voltage()) == 3.3

    def test_no_mock_config_when_not_mocking(self):
        """Test that mocks are not configured when mock_instruments=False."""
        from testerkit.instruments.mocks import Mock

        dmm = Mock(FakeDMM, measure_voltage=0.0)
        instruments = {"dmm": dmm}

        config = {
            "vectors": [{"vin": 5.0, "_mocks": {"dmm.measure_voltage": 3.3}}],
        }
        # mock_instruments=False
        harness = TestHarness(config=config, instruments=instruments, mock_instruments=False)

        with harness.step():
            with harness.run_vector(harness.vectors[0]):
                # Mock should not have been configured
                assert float(dmm.measure_voltage()) == 0.0

    def test_callable_mock_receives_context(self):
        """Test that callable mock values receive the current context."""
        from testerkit.instruments.mocks import Mock

        dmm = Mock(FakeDMM)
        instruments = {"dmm": dmm}

        # Callable that uses context to compute return value
        def dynamic_voltage(*, context=None):
            load = context.get_param("load", 0) if context else 0
            return 3.3 - load * 0.1  # Voltage droops with load

        config = {
            "vectors": [
                {"load": 0.0, "_mocks": {"dmm.measure_voltage": dynamic_voltage}},
                {"load": 1.0, "_mocks": {"dmm.measure_voltage": dynamic_voltage}},
                {"load": 2.0, "_mocks": {"dmm.measure_voltage": dynamic_voltage}},
            ],
        }
        harness = TestHarness(config=config, instruments=instruments, mock_instruments=True)

        measurements = []
        with harness.step():
            for vector in harness.vectors:
                with harness.run_vector(vector):
                    measurements.append(dmm.measure_voltage())

        assert measurements[0] == pytest.approx(3.3)  # load=0.0
        assert measurements[1] == pytest.approx(3.2)  # load=1.0
        assert measurements[2] == pytest.approx(3.1)  # load=2.0

    def test_dict_mock_for_scpi(self):
        """Test that dict mock values work for SCPI-style mocking."""
        from testerkit.instruments.mocks import Mock

        dmm = Mock(FakeDMM)
        instruments = {"dmm": dmm}

        config = {
            "vectors": [{"vin": 5.0}],
            "mocks": {
                "dmm.query": {
                    "MEAS:VOLT:DC?": "3.3",
                    "MEAS:CURR:DC?": "0.1",
                }
            },
        }
        harness = TestHarness(config=config, instruments=instruments, mock_instruments=True)

        with harness.step():
            with harness.run_vector(harness.vectors[0]):
                assert dmm.query("MEAS:VOLT:DC?") == "3.3"
                assert dmm.query("MEAS:CURR:DC?") == "0.1"
                assert dmm.query("UNKNOWN?") is None


class TestHarnessPrompt:
    """Tests for TestHarness.prompt method."""

    def test_prompt_formats_message(self):
        from testerkit.prompts import set_prompt_handler

        harness = TestHarness()
        captured_config = None

        def mock_handler(config):
            nonlocal captured_config
            captured_config = config
            return True

        set_prompt_handler(mock_handler)
        try:
            with harness.step():
                with harness.run_vector(Vector(temp=25, _index=0)):
                    harness.prompt("Set temperature to {temp}C")
        finally:
            set_prompt_handler(None)

        assert captured_config is not None
        assert captured_config.message == "Set temperature to 25C"

    def test_prompt_type_choice(self):
        from testerkit.prompts import set_prompt_handler

        harness = TestHarness()
        result = None

        def mock_handler(config):
            if config.prompt_type == "choice":
                return config.choices[0]
            return True

        set_prompt_handler(mock_handler)
        try:
            with harness.step():
                with harness.run_vector(Vector(_index=0)):
                    result = harness.prompt(
                        "Select option", prompt_type="choice", choices=["A", "B", "C"]
                    )
        finally:
            set_prompt_handler(None)

        assert result == "A"


class TestContext:
    """Tests for Context class (hierarchical context with scoped inheritance)."""

    def test_configure_adds_to_inputs(self):
        """Test that configure() adds values to inputs dict."""
        ctx = Context()
        ctx.configure("psu.voltage", 5.0)
        ctx.configure("temperature", 25)

        assert ctx.get_param("psu.voltage") == 5.0
        assert ctx.get_param("temperature") == 25
        assert ctx.params == {"psu.voltage": 5.0, "temperature": 25}

    def test_observe_adds_to_outputs(self):
        """Test that observe() adds values to outputs dict."""
        ctx = Context()
        ctx.observe("temp_probe.temperature", 24.8)
        ctx.observe("temp_probe.humidity", 45.2)

        assert ctx.get_observation("temp_probe.temperature") == 24.8
        assert ctx.get_observation("temp_probe.humidity") == 45.2
        assert ctx.observations == {"temp_probe.temperature": 24.8, "temp_probe.humidity": 45.2}

    def test_configure_all_bulk(self):
        """Test that configure_all() adds multiple inputs at once."""
        ctx = Context()
        ctx.configure_all({"psu.voltage": 5.0, "eload.current": 0.8})

        assert ctx.params == {"psu.voltage": 5.0, "eload.current": 0.8}

    def test_observe_all_bulk(self):
        """Test that observe_all() adds multiple outputs at once."""
        ctx = Context()
        ctx.observe_all({"temp_probe.temperature": 24.8, "temp_probe.humidity": 45.2})

        assert ctx.observations == {"temp_probe.temperature": 24.8, "temp_probe.humidity": 45.2}

    def test_get_default_value(self):
        """Test that get_param/get_observation return default when key missing."""
        ctx = Context()

        assert ctx.get_param("missing") is None
        assert ctx.get_param("missing", 42) == 42
        assert ctx.get_observation("missing") is None
        assert ctx.get_observation("missing", "default") == "default"

    def test_set_params_initializes_from_vector(self):
        """Test that set_params() sets initial values (from vector params)."""
        ctx = Context()
        ctx.set_params({"temperature": 25, "load": 0.8})

        assert ctx.params == {"temperature": 25, "load": 0.8}

    def test_set_observations_sets_observations(self):
        """Test that set_observations() sets observation values."""
        ctx = Context()
        ctx.set_observations({"temp_probe.temperature": 24.8, "temp_probe.humidity": 45.2})

        assert ctx.observations == {"temp_probe.temperature": 24.8, "temp_probe.humidity": 45.2}

    def test_child_creates_new_context_with_parent(self):
        """Test that child() creates a new context with this as parent."""
        parent = Context()
        parent.configure("operator", "jane")

        child = parent.child()

        assert child._parent is parent
        assert child.get_param("operator") == "jane"

    def test_child_inherits_inputs_from_parent(self):
        """Test that child context inherits inputs from parent chain."""
        run_ctx = Context()
        run_ctx.configure("operator", "jane")
        run_ctx.configure("station", "station_01")

        step_ctx = run_ctx.child()
        step_ctx.configure("fixture.id", "FIX-01")

        vector_ctx = step_ctx.child()
        vector_ctx.configure("temp", 25)

        # Vector sees all inherited values
        assert vector_ctx.get_param("operator") == "jane"
        assert vector_ctx.get_param("station") == "station_01"
        assert vector_ctx.get_param("fixture.id") == "FIX-01"
        assert vector_ctx.get_param("temp") == 25

        # Inputs property merges the full chain
        assert vector_ctx.params == {
            "operator": "jane",
            "station": "station_01",
            "fixture.id": "FIX-01",
            "temp": 25,
        }

    def test_child_inherits_outputs_from_parent(self):
        """Test that child context inherits outputs from parent chain."""
        run_ctx = Context()
        run_ctx.observe("start_time", "2026-01-15T10:00:00")

        step_ctx = run_ctx.child()
        step_ctx.observe("setup.duration", 5.2)

        vector_ctx = step_ctx.child()
        vector_ctx.observe("temp_probe.temp", 24.8)

        # Outputs property merges the full chain
        assert vector_ctx.observations == {
            "start_time": "2026-01-15T10:00:00",
            "setup.duration": 5.2,
            "temp_probe.temp": 24.8,
        }

    def test_child_can_override_parent_value(self):
        """Test that child can override a parent's value locally."""
        parent = Context()
        parent.configure("temp", 25)

        child = parent.child()
        child.configure("temp", 85)

        # Child sees its own value
        assert child.get_param("temp") == 85
        # Parent still has original value
        assert parent.get_param("temp") == 25

    def test_sibling_contexts_are_independent(self):
        """Test that sibling child contexts don't share data."""
        parent = Context()
        parent.configure("operator", "jane")

        child1 = parent.child()
        child1.configure("temp", 25)

        child2 = parent.child()
        child2.configure("temp", 85)

        # Each child has its own temp
        assert child1.get_param("temp") == 25
        assert child2.get_param("temp") == 85

        # But both inherit operator
        assert child1.get_param("operator") == "jane"
        assert child2.get_param("operator") == "jane"


class TestHarnessContext:
    """Tests for Context integration with TestHarness."""

    def test_context_property_available(self):
        """Test that harness has context property."""
        harness = TestHarness()
        assert isinstance(harness.context, Context)

    def test_run_context_persists_across_steps(self):
        """Test that run context is available across steps."""
        harness = TestHarness()
        harness.context.configure("operator", "jane")

        with harness.step():
            with harness.run_vector(Vector(_index=0)):
                # Run context value should be inherited
                assert harness.context.get_param("operator") == "jane"

        with harness.step():
            with harness.run_vector(Vector(_index=0)):
                # Still available in second step
                assert harness.context.get_param("operator") == "jane"

    def test_step_context_inherits_from_run(self):
        """Test that step context inherits from run context."""
        harness = TestHarness()
        harness.context.configure("operator", "jane")

        with harness.step():
            # In step but outside vector, context is step context
            harness.context.configure("fixture.id", "FIX-01")

            # Step context has both run and step values
            assert harness.context.get_param("operator") == "jane"
            assert harness.context.get_param("fixture.id") == "FIX-01"

    def test_vector_context_inherits_from_step_and_run(self):
        """Test that vector context inherits from step and run."""
        harness = TestHarness()
        harness.context.configure("operator", "jane")

        with harness.step():
            harness.context.configure("fixture.id", "FIX-01")

            with harness.run_vector(Vector(temp=25, _index=0)):
                # Vector context sees all levels
                assert harness.context.get_param("operator") == "jane"
                assert harness.context.get_param("fixture.id") == "FIX-01"
                assert harness.context.get_param("temp") == 25

    def test_vector_context_fresh_for_each_vector(self):
        """Test that each vector gets a fresh context."""
        harness = TestHarness()

        with harness.step():
            # First vector
            with harness.run_vector(Vector(temp=25, _index=0)):
                harness.context.observe("probe.temp", 24.8)
                assert harness.context.get_observation("probe.temp") == 24.8

            # Second vector - should not have first vector's observations
            with harness.run_vector(Vector(temp=85, _index=1)):
                assert harness.context.get_observation("probe.temp") is None

    def test_vector_params_in_context_inputs(self):
        """Test that vector params are in context inputs."""
        harness = TestHarness()

        with harness.step():
            with harness.run_vector(Vector(temperature=25, load=0.8, _index=0)):
                assert harness.context.get_param("temperature") == 25
                assert harness.context.get_param("load") == 0.8

    def test_observations_stored_in_test_vector(self):
        """Test that observations flow to TestVector.observations."""
        harness = TestHarness()

        with harness.step():
            with harness.run_vector(Vector(_index=0)) as tv:
                harness.context.observe("temp_probe.temperature", 24.8)
                harness.context.observe("temp_probe.humidity", 45.2)

        assert tv.observations == {
            "temp_probe.temperature": 24.8,
            "temp_probe.humidity": 45.2,
        }

    def test_inherited_inputs_stored_in_test_vector(self):
        """Test that inherited inputs are stored in TestVector.params."""
        harness = TestHarness()
        harness.context.configure("operator", "jane")

        with harness.step():
            harness.context.configure("fixture.id", "FIX-01")

            with harness.run_vector(Vector(temp=25, _index=0)) as tv:
                pass

        # TestVector params should include inherited values
        assert tv.params["operator"] == "jane"
        assert tv.params["fixture.id"] == "FIX-01"
        assert tv.params["temp"] == 25

    def test_step_context_not_visible_in_next_step(self):
        """Test that step context is discarded after step ends."""
        harness = TestHarness()

        with harness.step():
            harness.context.configure("step1.value", 100)
            assert harness.context.get_param("step1.value") == 100

        with harness.step():
            # Step context from previous step should not be visible
            assert harness.context.get_param("step1.value") is None

    def test_context_outside_step_is_run_context(self):
        """Test that context outside step returns run context."""
        harness = TestHarness()
        harness.context.configure("operator", "jane")

        # Outside step, context should be run context
        assert harness.context.get_param("operator") == "jane"
        harness.context.configure("global.value", 42)
        assert harness.context.get_param("global.value") == 42


class TestHarnessSpecId:
    """Tests for characteristic propagation in TestHarness."""

    def test_measure_copies_spec_id_from_limit(self):
        """Test that measure() copies characteristic from resolved limit."""
        limit = Limit(
            low=3.0,
            high=3.6,
            unit="V",
            characteristic="output_voltage",
            spec_ref="Table 4.2 @ temp=25",
        )
        harness = TestHarness()

        with harness.step():
            with harness.run_vector(Vector(_index=0)):
                m = harness.measure("vout", 3.3, limit=limit)

        assert m.characteristic == "output_voltage"
        assert m.spec_ref == "Table 4.2 @ temp=25"

    def test_measure_spec_id_none_without_limit(self):
        """Test that characteristic is None when no limit is provided."""
        harness = TestHarness()

        with harness.step():
            with harness.run_vector(Vector(_index=0)):
                m = harness.measure("vout", 3.3)

        assert m.characteristic is None
        assert m.spec_ref is None


class TestRunVectorWithoutStep:
    """``run_vector`` used with a run scope and no ``step()`` around it."""

    def test_vectors_land_in_one_step_and_are_announced(self):
        # A context of its own: this suite's run and step must not be current.
        Context_().run(self._check)

    def _check(self):
        from testerkit.execution._state import get_current_run_scope, get_current_step
        from testerkit.execution.run_scope import RunScope

        events = []
        logger = RunScope(uut_serial="SN1", station_definition=None)
        log = type("Log", (), {"emit": lambda self, event: events.append(event)})()
        logger.event_log = cast("EventLog", log)
        harness = TestHarness(
            config={"vectors": [{"vin": 1}, {"vin": 2}]},
            logger=logger,
            step_name="rail",
            session_id=logger.test_run.session_id,
        )
        for vector in harness.vectors:
            with harness.run_vector(vector):
                harness.context.observe("temp", 20 + vector["vin"])
                harness.measure("vout", float(vector["vin"]))
        with pytest.raises(RuntimeError), harness.run_vector(harness.vectors[1]):
            raise RuntimeError("supply tripped")
        assert get_current_run_scope() is None

        run = logger.finalize()

        assert get_current_step() is None
        (step,) = run.steps
        assert step.name == "rail"
        assert [len(v.measurements) for v in step.vectors] == [1, 1, 0]
        assert [v.observations["temp"] for v in step.vectors[:2]] == [21, 22]
        assert run.outcome == Outcome.ERRORED
        started = [e for e in events if type(e).__name__ == "VectorStarted"]
        assert [e.inputs["vin"] for e in started] == [1, 2, 2]
