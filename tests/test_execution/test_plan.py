"""Tests for `litmus.execution.plan` — the sequence-to-ResolvedStep walker."""

from __future__ import annotations

import pytest

from litmus.config.test_config import TestSequenceConfig, TestStepConfig
from litmus.execution.plan import (
    ResolvedStep,
    build_flat_plan_from_items,
    build_plan,
)


def _seq(seq_id: str, *steps: TestStepConfig, description: str = "x") -> TestSequenceConfig:
    return TestSequenceConfig(id=seq_id, description=description, steps=list(steps))


def _loader_from(seqs: list[TestSequenceConfig]):
    by_id = {s.id: s for s in seqs}
    return lambda sid: by_id.get(sid)


# ---------------------------------------------------------------------------
# Flat sequence — leaves only
# ---------------------------------------------------------------------------


class TestFlatSequence:
    def test_single_test_step(self):
        seq = _seq(
            "root",
            TestStepConfig(id="a", test="tests/test_a.py::test_a"),
        )
        plan = build_plan(seq, _loader_from([seq]))

        assert plan.planned_index == ()
        assert plan.step_path == "root"
        assert plan.sequence_lineage == []
        assert plan.step_config is None
        assert len(plan.children) == 1

        leaf = plan.children[0]
        assert leaf.planned_index == (0,)
        assert leaf.step_path == "root/a"
        assert leaf.sequence_lineage == ["root"]
        assert leaf.step_config is not None
        assert leaf.step_config.test == "tests/test_a.py::test_a"
        assert leaf.children == []
        assert leaf.is_leaf
        assert not leaf.is_group

    def test_indexing_runs_sequentially(self):
        seq = _seq(
            "root",
            TestStepConfig(id="a", test="t::a"),
            TestStepConfig(id="b", test="t::b"),
            TestStepConfig(id="c", test="t::c"),
        )
        plan = build_plan(seq, _loader_from([seq]))
        assert [n.planned_index for n in plan.children] == [(0,), (1,), (2,)]
        assert [n.step_path for n in plan.children] == ["root/a", "root/b", "root/c"]


# ---------------------------------------------------------------------------
# Nested sub-sequences
# ---------------------------------------------------------------------------


class TestNestedSequences:
    def test_sub_sequence_expands_inline(self):
        warmup = _seq(
            "warmup",
            TestStepConfig(id="v", test="t::v"),
            TestStepConfig(id="i", test="t::i"),
        )
        root = _seq(
            "root",
            TestStepConfig(id="warm", sequence="warmup"),
            TestStepConfig(id="run", test="t::run"),
        )
        plan = build_plan(root, _loader_from([root, warmup]))

        assert [n.step_path for n in plan.children] == ["root/warm", "root/run"]
        warm = plan.children[0]
        assert warm.is_group
        assert warm.sequence_lineage == ["root"]
        assert [c.step_path for c in warm.children] == ["root/warm/v", "root/warm/i"]
        for child in warm.children:
            assert child.sequence_lineage == ["root", "warmup"]

    def test_leaves_walker_returns_flat_list(self):
        warmup = _seq(
            "warmup",
            TestStepConfig(id="v", test="t::v"),
            TestStepConfig(id="i", test="t::i"),
        )
        root = _seq(
            "root",
            TestStepConfig(id="warm", sequence="warmup"),
            TestStepConfig(id="run", test="t::run"),
        )
        plan = build_plan(root, _loader_from([root, warmup]))
        leaf_paths = [n.step_path for n in plan.leaves()]
        assert leaf_paths == ["root/warm/v", "root/warm/i", "root/run"]


# ---------------------------------------------------------------------------
# Repetition — same sub-sequence called twice
# ---------------------------------------------------------------------------


class TestRepetition:
    def test_same_sub_seq_called_twice(self):
        warmup = _seq("warmup", TestStepConfig(id="v", test="t::v"))
        root = _seq(
            "root",
            TestStepConfig(id="warm", sequence="warmup"),
            TestStepConfig(id="warm", sequence="warmup"),
        )
        plan = build_plan(root, _loader_from([root, warmup]))

        assert len(plan.children) == 2
        a, b = plan.children
        assert a.step_config is not None and b.step_config is not None
        assert a.step_config.id == b.step_config.id == "warm"
        assert a.repetition_index == 0
        assert b.repetition_index == 1
        # Distinct call-sites — planned_ids must differ.
        assert a.planned_id != b.planned_id

    def test_same_test_step_id_twice(self):
        root = _seq(
            "root",
            TestStepConfig(id="m", test="t::m"),
            TestStepConfig(id="m", test="t::m"),
        )
        plan = build_plan(root, _loader_from([root]))
        assert [c.repetition_index for c in plan.children] == [0, 1]
        assert plan.children[0].planned_id != plan.children[1].planned_id


# ---------------------------------------------------------------------------
# Outer vectors on sub-sequence calls
# ---------------------------------------------------------------------------


class TestOuterVectors:
    def test_product_expansion_clones_subtree(self):
        warmup = _seq("warmup", TestStepConfig(id="v", test="t::v"))
        root = _seq(
            "root",
            TestStepConfig(
                id="warm",
                sequence="warmup",
                vectors={"expand": "product", "temp": [25, 55, 85]},
            ),
        )
        plan = build_plan(root, _loader_from([root, warmup]))

        assert len(plan.children) == 3
        assert [c.outer_vectors["temp"] for c in plan.children] == [25, 55, 85]
        assert [c.repetition_index for c in plan.children] == [0, 1, 2]
        # Descendants inherit outer_vectors.
        for call in plan.children:
            assert len(call.children) == 1
            assert call.children[0].outer_vectors == call.outer_vectors

    def test_vectors_on_test_step_not_expanded_here(self):
        # Test-step vectors stay with the harness (inner loop). build_plan
        # emits a single ResolvedStep for the test step regardless.
        root = _seq(
            "root",
            TestStepConfig(
                id="m",
                test="t::m",
                vectors={"expand": "product", "v": [1.0, 2.0, 3.0]},
            ),
        )
        plan = build_plan(root, _loader_from([root]))
        assert len(plan.children) == 1
        assert plan.children[0].outer_vectors == {}

    def test_nested_outer_vectors_merge(self):
        inner = _seq("inner", TestStepConfig(id="t", test="t::t"))
        outer = _seq(
            "outer",
            TestStepConfig(
                id="inner_call",
                sequence="inner",
                vectors={"expand": "product", "freq": [1, 2]},
            ),
        )
        root = _seq(
            "root",
            TestStepConfig(
                id="outer_call",
                sequence="outer",
                vectors={"expand": "product", "temp": [25, 55]},
            ),
        )
        plan = build_plan(root, _loader_from([root, outer, inner]))

        leaves = plan.leaves()
        assert len(leaves) == 2 * 2  # 2 temps × 2 freqs
        combos = sorted((leaf.outer_vectors["temp"], leaf.outer_vectors["freq"]) for leaf in leaves)
        assert combos == [(25, 1), (25, 2), (55, 1), (55, 2)]


# ---------------------------------------------------------------------------
# Cycle detection + missing-sequence errors
# ---------------------------------------------------------------------------


class TestErrors:
    def test_direct_cycle(self):
        # A references B, B references A.
        a = _seq("a", TestStepConfig(id="call_b", sequence="b"))
        b = _seq("b", TestStepConfig(id="call_a", sequence="a"))
        with pytest.raises(ValueError, match="Circular sequence reference"):
            build_plan(a, _loader_from([a, b]))

    def test_self_cycle(self):
        a = _seq("a", TestStepConfig(id="self", sequence="a"))
        with pytest.raises(ValueError, match="Circular sequence reference"):
            build_plan(a, _loader_from([a]))

    def test_missing_sub_sequence(self):
        root = _seq("root", TestStepConfig(id="missing", sequence="ghost"))
        with pytest.raises(LookupError, match="Sequence not found: ghost"):
            build_plan(root, _loader_from([root]))


# ---------------------------------------------------------------------------
# Flat pytest plan (bare pytest, no --sequence)
# ---------------------------------------------------------------------------


class TestFlatPytestPlan:
    def test_one_leaf_per_node_id(self):
        plan = build_flat_plan_from_items(["tests/test_a.py::test_x", "tests/test_a.py::test_y"])
        assert plan.step_config is None
        assert plan.step_path == ""
        assert len(plan.children) == 2
        first, second = plan.children
        assert first.step_config is not None
        assert first.step_config.test == "tests/test_a.py::test_x"
        assert first.planned_index == (0,)
        assert second.planned_index == (1,)
        assert all(c.sequence_lineage == [] for c in plan.children)


# ---------------------------------------------------------------------------
# Step-config preservation — authored fields survive the walk
# ---------------------------------------------------------------------------


class TestStepConfigPreserved:
    def test_authored_fields_accessible_via_step_config(self):
        root = _seq(
            "root",
            TestStepConfig(
                id="earlier",
                test="t::e",
            ),
            TestStepConfig(
                id="m",
                test="t::m",
                aliases={"dmm": "my_dmm"},
                retry=None,
                raise_on_fail=True,
                skip_on=["earlier"],
            ),
        )
        plan = build_plan(root, _loader_from([root]))
        leaf = plan.children[1]
        assert leaf.step_config is not None
        # Single source of truth — no fields are copied onto ResolvedStep itself.
        assert leaf.step_config.aliases == {"dmm": "my_dmm"}
        assert leaf.step_config.raise_on_fail is True
        assert leaf.step_config.skip_on == ["earlier"]
        # Plan-build time resolves sibling step-id refs to planned_ids.
        earlier = plan.children[0]
        assert leaf.resolved_skip_on == [("earlier", earlier.planned_id)]

    def test_dangling_skip_on_ref_warns_and_is_dropped(self):
        root = _seq(
            "root",
            TestStepConfig(id="m", test="t::m", skip_on=["not_a_sibling"]),
        )
        with pytest.warns(UserWarning, match="skip_on reference 'not_a_sibling'"):
            plan = build_plan(root, _loader_from([root]))
        leaf = plan.children[0]
        assert leaf.resolved_skip_on == []

    def test_sync_step_is_included_as_leaf(self):
        """Sync steps are runtime leaves alongside test steps.

        They have no pytest node-id (so `_index_test_leaves_by_nodeid`
        skips them), but the plan walker still exposes them via `.leaves()` so
        the plugin's sync hooks can drive them in order.
        """
        root = _seq(
            "root",
            TestStepConfig(id="before", test="t::before"),
            TestStepConfig(id="soak", sync="thermal_soak"),
            TestStepConfig(id="after", test="t::after"),
        )
        plan = build_plan(root, _loader_from([root]))

        leaves = plan.leaves()
        assert [leaf.step_path for leaf in leaves] == [
            "root/before",
            "root/soak",
            "root/after",
        ]
        soak = leaves[1]
        assert soak.is_leaf
        assert soak.step_config is not None
        assert soak.step_config.sync == "thermal_soak"
        assert soak.step_config.test is None


# ---------------------------------------------------------------------------
# ResolvedStep helper properties
# ---------------------------------------------------------------------------


class TestResolvedStepHelpers:
    def test_walk_is_depth_first(self):
        warmup = _seq(
            "warmup",
            TestStepConfig(id="v", test="t::v"),
            TestStepConfig(id="i", test="t::i"),
        )
        root = _seq(
            "root",
            TestStepConfig(id="warm", sequence="warmup"),
            TestStepConfig(id="run", test="t::run"),
        )
        plan = build_plan(root, _loader_from([root, warmup]))
        paths = [n.step_path for n in plan.walk()]
        assert paths == [
            "root",
            "root/warm",
            "root/warm/v",
            "root/warm/i",
            "root/run",
        ]

    def test_is_leaf_and_is_group(self):
        root = _seq("root", TestStepConfig(id="a", test="t::a"))
        plan = build_plan(root, _loader_from([root]))
        assert plan.is_group  # root has children
        assert not plan.is_leaf
        leaf = plan.children[0]
        assert leaf.is_leaf
        assert not leaf.is_group


def test_resolved_step_forward_reference_resolves():
    # Sanity: constructing a nested ResolvedStep directly works after model_rebuild.
    child = ResolvedStep(
        planned_index=(0,),
        step_path="root/a",
        sequence_lineage=["root"],
        step_config=TestStepConfig(id="a", test="t::a"),
    )
    parent = ResolvedStep(
        planned_index=(),
        step_path="root",
        children=[child],
    )
    assert parent.children[0].step_path == "root/a"
