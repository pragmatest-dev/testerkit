"""Resolved execution plan — turns authored sequences into runtime call-site trees.

`TestSequenceConfig` is the authored shape: steps reference tests, other
sequences, or sync points. At runtime we need *per-call-site* identity because
the same test can appear under multiple parents (and a sub-sequence can be
called more than once) — each call-site has its own outer vectors, aliases,
limits, skip predicates, and retry config.

`ResolvedStep` wraps one `TestStepConfig` (the authored step — single source
of truth) with the runtime identity fields: where this call-site sits in the
plan, which ancestors led to it, how many previous repetitions there are, and
which outer-loop vector values are stamped on it.

`build_plan(seq, loader)` walks a root sequence and returns the root node of
the resolved tree. `build_flat_plan_from_items(items)` synthesizes an
equivalent flat tree from collected pytest items when no sequence is in play.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Mapping
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from litmus.config.test_config import TestSequenceConfig, TestStepConfig
from litmus.execution.vectors import Vector, expand_vectors


class ResolvedStep(BaseModel):
    """A `TestStepConfig` resolved for one specific call-site at runtime.

    `step_config` is the authored step (possibly `None` for the synthetic
    root node that represents the run as a whole). Everything else is
    runtime-stamped identity: where this call-site sits in the plan, which
    sequence expansions led to it, and which outer-loop vector values it
    inherited.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    planned_id: str = Field(
        default_factory=lambda: str(uuid4()),
        description=(
            "Stable per-call-site identity. Stored as the string form of a "
            "UUID4 so it's safe to use as a dict key, a pytest parametrize "
            "value, and a parquet column without further coercion."
        ),
    )
    planned_index: tuple[int, ...]
    step_path: str
    sequence_lineage: list[str] = Field(default_factory=list)
    repetition_index: int = 0
    outer_vectors: dict[str, Any] = Field(default_factory=dict)
    step_config: TestStepConfig | None = None
    children: list[ResolvedStep] = Field(default_factory=list)
    # `(step_id, planned_id)` pairs — authored `skip_on` step-ids resolved
    # against sibling planned_ids at walk time. A single authored step-id may
    # resolve to multiple planned_ids when the target was vector-expanded.
    resolved_skip_on: list[tuple[str, str]] = Field(default_factory=list)

    @property
    def is_leaf(self) -> bool:
        """True for test/sync call-sites — runtime leaves.

        Both `test:` and `sync:` steps are plan leaves, but only `test:` leaves
        become pytest items; `sync:` steps have no node-id and are driven by
        the plugin's sync hooks instead.
        """
        return (
            not self.children
            and self.step_config is not None
            and (self.step_config.test is not None or self.step_config.sync is not None)
        )

    @property
    def is_group(self) -> bool:
        """True for sub-sequence call-sites and the synthetic root."""
        return bool(self.children)

    def walk(self) -> list[ResolvedStep]:
        """Depth-first walk, including this node."""
        out: list[ResolvedStep] = [self]
        for child in self.children:
            out.extend(child.walk())
        return out

    def leaves(self) -> list[ResolvedStep]:
        """All leaf nodes in depth-first order."""
        return [n for n in self.walk() if n.is_leaf]


# Pydantic v2 needs this for forward references to self-types in containers.
ResolvedStep.model_rebuild()


SequenceLoader = Callable[[str], TestSequenceConfig | None]


def build_parent_index(root: ResolvedStep) -> dict[str, ResolvedStep | None]:
    """Return a `planned_id → parent ResolvedStep` map for the resolved tree.

    The synthetic root maps to `None`; every other node maps to the node
    whose `children` list contains it. Used by the plugin to compute each
    leaf's ancestor groups without threading parent pointers through the
    model (pydantic + self-referential types = headaches).
    """
    parent_by_id: dict[str, ResolvedStep | None] = {root.planned_id: None}

    def _walk(node: ResolvedStep) -> None:
        for child in node.children:
            parent_by_id[child.planned_id] = node
            _walk(child)

    _walk(root)
    return parent_by_id


def build_plan(sequence: TestSequenceConfig, loader: SequenceLoader) -> ResolvedStep:
    """Walk a root `TestSequenceConfig` into a tree of `ResolvedStep` nodes.

    `loader(seq_id)` resolves a sub-sequence referenced by a step. Returning
    `None` signals "sequence not found" — the walker raises `LookupError`.

    Raises:
        ValueError: on circular sequence references.
        LookupError: when a referenced sub-sequence is unknown to the loader.
    """
    children = _expand_steps(
        steps=list(sequence.steps or []),
        loader=loader,
        parent_planned_index=(),
        parent_step_path=sequence.id,
        lineage=[sequence.id],
        outer_vectors={},
        visited={sequence.id},
    )
    return ResolvedStep(
        planned_index=(),
        step_path=sequence.id,
        sequence_lineage=[],
        outer_vectors={},
        step_config=None,
        children=children,
    )


def build_flat_plan_from_items(node_ids: list[str]) -> ResolvedStep:
    """Synthesize a flat plan tree from a list of pytest node-ids.

    Used when pytest runs without `--sequence`: every collected item becomes
    a leaf under a synthetic root. Each leaf's `step_config` is a minimal
    `TestStepConfig` with `id=node_id` and `test=node_id`.
    """
    children: list[ResolvedStep] = []
    for i, node_id in enumerate(node_ids):
        cfg = TestStepConfig(id=node_id, test=node_id)
        children.append(
            ResolvedStep(
                planned_index=(i,),
                step_path=node_id,
                sequence_lineage=[],
                outer_vectors={},
                step_config=cfg,
                children=[],
            )
        )
    return ResolvedStep(
        planned_index=(),
        step_path="",
        sequence_lineage=[],
        outer_vectors={},
        step_config=None,
        children=children,
    )


# ---------------------------------------------------------------------------
# Internal walker
# ---------------------------------------------------------------------------


def _expand_steps(
    *,
    steps: list[TestStepConfig],
    loader: SequenceLoader,
    parent_planned_index: tuple[int, ...],
    parent_step_path: str,
    lineage: list[str],
    outer_vectors: dict[str, Any],
    visited: set[str],
) -> list[ResolvedStep]:
    """Expand a flat list of authored steps into resolved siblings.

    Handles per-sibling:
    - sub-sequence lookup + recursion (with cycle detection)
    - repetition counting when the same `step.id` appears multiple times
    - outer-vector expansion for `sequence:` steps
    - `skip_on` step-id resolution against sibling `planned_id`s
    """
    resolved: list[ResolvedStep] = []
    rep_counter: dict[str, int] = {}

    for step in steps:
        expansions = _expand_step(
            step=step,
            loader=loader,
            parent_planned_index=parent_planned_index,
            parent_step_path=parent_step_path,
            lineage=lineage,
            sibling_outer_vectors=outer_vectors,
            visited=visited,
            next_sibling_index=len(resolved),
            rep_counter=rep_counter,
        )
        resolved.extend(expansions)

    _resolve_sibling_skip_on(resolved, parent_step_path)
    return resolved


def _resolve_sibling_skip_on(siblings: list[ResolvedStep], parent_step_path: str) -> None:
    """Fill in `resolved_skip_on` on each sibling by looking up step-id refs.

    `skip_on` is authored as a list of sibling step-ids. A vector-expanded
    step produces multiple `ResolvedStep`s with the same `step_config.id`;
    each authored reference resolves to *all* matching `planned_id`s, so
    outcome checks treat "any iteration of that step failed" as a skip signal.
    """
    by_step_id: dict[str, list[str]] = {}
    for sibling in siblings:
        if sibling.step_config is not None:
            by_step_id.setdefault(sibling.step_config.id, []).append(sibling.planned_id)

    for sibling in siblings:
        if sibling.step_config is None or not sibling.step_config.skip_on:
            continue
        pairs: list[tuple[str, str]] = []
        for dep_step_id in sibling.step_config.skip_on:
            targets = by_step_id.get(dep_step_id)
            if not targets:
                # stacklevel=3 skips the two closest walker frames
                # (_resolve_sibling_skip_on → _expand_steps) so the warning
                # surfaces at their caller: `build_plan()` for top-level
                # steps, or `_expand_sequence_reference()` when a sub-sequence
                # is being inlined. Either is a reasonable place for an
                # authoring-time warning — the point is to hide the internal
                # walker frames from the location.
                warnings.warn(
                    f"skip_on reference '{dep_step_id}' on step "
                    f"'{sibling.step_path}' did not match any sibling step id "
                    f"under '{parent_step_path or '<root>'}'; dependency is "
                    "silently ignored. Fix: use a sibling step's id.",
                    stacklevel=3,
                )
                continue
            pairs.extend((dep_step_id, target) for target in targets)
        sibling.resolved_skip_on = pairs


def _expand_step(
    *,
    step: TestStepConfig,
    loader: SequenceLoader,
    parent_planned_index: tuple[int, ...],
    parent_step_path: str,
    lineage: list[str],
    sibling_outer_vectors: dict[str, Any],
    visited: set[str],
    next_sibling_index: int,
    rep_counter: dict[str, int],
) -> list[ResolvedStep]:
    """Expand one authored step into one-or-more resolved nodes (for vectors)."""
    step_path = f"{parent_step_path}/{step.id}" if parent_step_path else step.id

    # Vectors on a `sequence:` step clone the subtree per combination.
    # Vectors on a `test:` step are inner-loop and stay in the harness.
    if step.sequence and step.vectors:
        vector_iterations = _materialize_vectors(step.vectors)
    else:
        vector_iterations = [Vector(_index=0)]

    resolved_nodes: list[ResolvedStep] = []
    for vector in vector_iterations:
        sibling_index = next_sibling_index + len(resolved_nodes)
        planned_index = parent_planned_index + (sibling_index,)
        repetition_index = rep_counter.get(step.id, 0)
        rep_counter[step.id] = repetition_index + 1

        # Merge outer vectors: caller's outer_vectors + this step's vectors (if any).
        node_outer_vectors = {**sibling_outer_vectors, **vector.params()}

        children: list[ResolvedStep]
        if step.sequence:
            children = _expand_sequence_reference(
                seq_id=step.sequence,
                loader=loader,
                parent_planned_index=planned_index,
                parent_step_path=step_path,
                lineage=lineage,
                outer_vectors=node_outer_vectors,
                visited=visited,
            )
        else:
            children = []

        resolved_nodes.append(
            ResolvedStep(
                planned_index=planned_index,
                step_path=step_path,
                sequence_lineage=list(lineage),
                repetition_index=repetition_index,
                outer_vectors=node_outer_vectors,
                step_config=step,
                children=children,
            )
        )
    return resolved_nodes


def _expand_sequence_reference(
    *,
    seq_id: str,
    loader: SequenceLoader,
    parent_planned_index: tuple[int, ...],
    parent_step_path: str,
    lineage: list[str],
    outer_vectors: dict[str, Any],
    visited: set[str],
) -> list[ResolvedStep]:
    """Resolve a `sequence:` reference and expand its steps as children."""
    if seq_id in visited:
        raise ValueError(f"Circular sequence reference: {' -> '.join([*lineage, seq_id])}")
    sub_seq = loader(seq_id)
    if sub_seq is None:
        raise LookupError(f"Sequence not found: {seq_id}")

    return _expand_steps(
        steps=list(sub_seq.steps or []),
        loader=loader,
        parent_planned_index=parent_planned_index,
        parent_step_path=parent_step_path,
        lineage=[*lineage, seq_id],
        outer_vectors=outer_vectors,
        visited={*visited, seq_id},
    )


def _materialize_vectors(raw: Any) -> list[Vector]:
    """Normalize a step's authored `vectors` field into `Vector` iterations.

    `TestStepConfig.vectors` is `list[dict] | dict | None` per the schema but
    a step author may also pass a `VectorConfig` model in-memory, which we
    dump to a plain dict before expansion.
    """
    if raw is None:
        return [Vector(_index=0)]
    if isinstance(raw, BaseModel):
        raw = raw.model_dump(exclude_none=True)
    if not isinstance(raw, (Mapping, list)):
        raise TypeError(f"Unsupported vectors value: {type(raw).__name__}")
    return expand_vectors(raw)
