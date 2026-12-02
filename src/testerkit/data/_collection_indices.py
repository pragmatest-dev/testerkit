"""Runner-neutral assignment of sequence-relative step + vector indices.

The pytest plugin extracts ``(module, class_name, function)`` from each
collected item; this module turns that list into the ``step_index`` /
``vector_index`` / ``vector_count_planned`` triples consumers need.  The
algorithm is identical for any runner that produces an ordered list of
test executions grouped by logical step — only the per-runner attribute
extraction stays in the runner-specific plugin.

* ``step_index`` is the step's **position in the run's manifest**: the order its logical
  step first appears among the collected items, unique per run (every class, call and
  module-level step takes its own), shared by all variants of the same logical step.
* ``vector_index`` is the 0-based position within the sweep expansion
  for that step.
* ``vector_count_planned`` records the manifest's intent so consumers
  can detect unrun vectors after the run.
"""

from __future__ import annotations

from collections import defaultdict

# Identity key for a logical step: (module_name, class_name, function_name).
# Empty strings stand in for missing components so the tuple is hashable
# and ordered consistently.
StepKey = tuple[str, str, str]


def assign_indices(keys: list[StepKey]) -> list[tuple[int, int, int]]:
    """Compute ``(step_index, vector_index, vector_count_planned)`` per key.

    Caller-supplied ``keys`` must already be in execution order — the
    function preserves order and assigns indices accordingly.

    Args:
        keys: One :data:`StepKey` per item, in collection / execution order.
            The same step running multiple sweep variants appears N times.

    Returns:
        A list of triples, parallel to ``keys``.  Variants of the same
        logical step share ``step_index`` and differ only in
        ``vector_index``.
    """
    # First pass: count occurrences of each key for vector_count_planned.
    group_count: dict[StepKey, int] = defaultdict(int)
    for key in keys:
        group_count[key] += 1

    # Second pass: walk in order assigning step_index per logical step (its first position)
    # and vector_index per key.
    step_index_of: dict[StepKey, int] = {}
    seen_in_group: dict[StepKey, int] = {}

    out: list[tuple[int, int, int]] = []
    for key in keys:
        step_idx = step_index_of.setdefault(key, len(step_index_of))

        vec_idx = seen_in_group.get(key, 0)
        seen_in_group[key] = vec_idx + 1

        out.append((step_idx, vec_idx, group_count[key]))
    return out
