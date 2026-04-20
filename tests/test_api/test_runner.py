"""Tests for `litmus.api.runner.TestRunner`."""

from __future__ import annotations

from litmus.api.runner import TestRunner
from litmus.config.test_config import TestSequenceConfig, TestStepConfig


def _runner_with_sequences(*sequences: TestSequenceConfig) -> TestRunner:
    runner = TestRunner()
    runner._sequences = {s.id: s for s in sequences}
    return runner


class TestExpandSequence:
    def test_returns_test_node_ids_in_plan_order(self):
        seq = TestSequenceConfig(
            id="root",
            description="x",
            steps=[
                TestStepConfig(id="a", test="tests/test_a.py::test_a"),
                TestStepConfig(id="b", test="tests/test_a.py::test_b"),
            ],
        )
        runner = _runner_with_sequences(seq)

        assert runner._expand_sequence("root") == [
            "tests/test_a.py::test_a",
            "tests/test_a.py::test_b",
        ]

    def test_missing_sequence_returns_empty(self):
        runner = _runner_with_sequences()
        assert runner._expand_sequence("nonexistent") == []

    def test_sync_steps_are_excluded_from_expansion(self):
        """pytest can't run sync steps — they have no node-id — so the
        expander must drop them while keeping surrounding test leaves."""
        seq = TestSequenceConfig(
            id="root",
            description="x",
            steps=[
                TestStepConfig(id="before", test="tests/test_a.py::test_before"),
                TestStepConfig(id="soak", sync="thermal_soak"),
                TestStepConfig(id="after", test="tests/test_a.py::test_after"),
            ],
        )
        runner = _runner_with_sequences(seq)

        assert runner._expand_sequence("root") == [
            "tests/test_a.py::test_before",
            "tests/test_a.py::test_after",
        ]

    def test_nested_sub_sequences_are_flattened(self):
        warmup = TestSequenceConfig(
            id="warmup",
            description="x",
            steps=[
                TestStepConfig(id="v", test="tests/test_a.py::test_v"),
                TestStepConfig(id="i", test="tests/test_a.py::test_i"),
            ],
        )
        root = TestSequenceConfig(
            id="root",
            description="x",
            steps=[
                TestStepConfig(id="warm", sequence="warmup"),
                TestStepConfig(id="run", test="tests/test_a.py::test_run"),
            ],
        )
        runner = _runner_with_sequences(root, warmup)

        assert runner._expand_sequence("root") == [
            "tests/test_a.py::test_v",
            "tests/test_a.py::test_i",
            "tests/test_a.py::test_run",
        ]
