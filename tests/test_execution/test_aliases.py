"""Tests for per-step instrument role aliases."""

import pytest

from litmus.config.test_config import TestSequenceConfig, TestStepConfig
from litmus.execution.accessors import InstrumentAccessor
from litmus.execution.plan import build_plan
from litmus.execution.plugin import (
    _load_step_aliases_and_configs,
    set_current_step_aliases,
)


class TestStepConfigAliases:
    """Test that aliases field works on TestStepConfig."""

    def test_aliases_default_empty(self):
        step = TestStepConfig(id="s1", test="tests/test_foo.py::test_bar")
        assert step.aliases == {}

    def test_aliases_parsed(self):
        step = TestStepConfig(
            id="s1",
            test="tests/test_foo.py::test_bar",
            aliases={"dmm": "precision_dmm", "psu": "bench_psu"},
        )
        assert step.aliases == {"dmm": "precision_dmm", "psu": "bench_psu"}


class TestLoadStepAliases:
    """Aliases and configs come from the resolved plan, keyed by planned_id."""

    def _build(self, seq: TestSequenceConfig):
        loader = lambda _sid: None  # noqa: E731 — no sub-sequences in these cases
        return build_plan(seq, loader), seq

    def test_load_from_sequence(self):
        seq = TestSequenceConfig(
            id="my_seq",
            description="test",
            steps=[
                TestStepConfig(
                    id="step1",
                    test="tests/test_a.py::test_one",
                    aliases={"dmm": "precision_dmm"},
                ),
                TestStepConfig(id="step2", test="tests/test_a.py::test_two"),
                TestStepConfig(
                    id="step3",
                    test="tests/test_b.py::test_three",
                    aliases={"dmm": "fast_dmm", "psu": "bench_psu"},
                ),
            ],
        )
        plan_root, seq = self._build(seq)
        aliases, _configs = _load_step_aliases_and_configs(plan_root, seq)

        # Keyed by planned_id; verify through (path, value) pairs.
        by_path = {leaf.step_path: aliases.get(leaf.planned_id, {}) for leaf in plan_root.leaves()}
        assert by_path == {
            "my_seq/step1": {"dmm": "precision_dmm"},
            "my_seq/step2": {},
            "my_seq/step3": {"dmm": "fast_dmm", "psu": "bench_psu"},
        }

    def test_no_plan_returns_empty(self):
        aliases, configs = _load_step_aliases_and_configs(None, None)
        assert aliases == {}
        assert configs == {}


class TestAccessorWithAliases:
    """Test InstrumentAccessor resolves through step aliases contextvar."""

    def test_accessor_resolves_alias(self):
        instruments = {"precision_dmm": "fake_precision", "fast_dmm": "fake_fast"}
        records = {}
        accessor = InstrumentAccessor(instruments, records)

        set_current_step_aliases({"dmm": "precision_dmm"})
        try:
            result = accessor("dmm")
            assert result == "fake_precision"
        finally:
            set_current_step_aliases({})

    def test_accessor_falls_through_without_alias(self):
        instruments = {"dmm": "direct_dmm"}
        records = {}
        accessor = InstrumentAccessor(instruments, records)

        set_current_step_aliases({})
        try:
            result = accessor("dmm")
            assert result == "direct_dmm"
        finally:
            set_current_step_aliases({})

    def test_accessor_alias_target_missing_raises(self):
        instruments = {"dmm": "some_dmm"}
        records = {}
        accessor = InstrumentAccessor(instruments, records)

        set_current_step_aliases({"dmm": "nonexistent"})
        try:
            with pytest.raises(KeyError, match="Alias 'dmm' targets 'nonexistent'"):
                accessor("dmm")
        finally:
            set_current_step_aliases({})

    def test_roles_includes_aliases(self):
        instruments = {"precision_dmm": "x", "psu": "y"}
        records = {}
        accessor = InstrumentAccessor(instruments, records)

        set_current_step_aliases({"dmm": "precision_dmm"})
        try:
            roles = accessor.roles()
            assert "dmm" in roles
            assert "precision_dmm" in roles
            assert "psu" in roles
        finally:
            set_current_step_aliases({})

    def test_alias_deduplication_same_object(self):
        """Two aliases to same role return the same object instance."""
        shared_inst = object()
        instruments = {"precision_dmm": shared_inst}
        records = {}
        accessor = InstrumentAccessor(instruments, records)

        set_current_step_aliases({"dmm": "precision_dmm", "meter": "precision_dmm"})
        try:
            assert accessor("dmm") is accessor("meter")
        finally:
            set_current_step_aliases({})
