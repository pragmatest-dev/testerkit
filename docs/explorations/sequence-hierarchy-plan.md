# Fix sequence expansion to retain hierarchy and compute per-call-site context

## STATUS — 2026-04-23

**Phases A–D shipped. Phase E pending (deferred for ADR).**

Shipped commits on this branch:

| Phase | Commit  | Subject |
|-------|---------|---------|
| A+B   | c5130c4 | Single `ResolvedStep` walker, per-call-site identity |
| C     | 8540a66 | Populate `step_path` / `parent_path` + group rows |
| D     | 7b1c74f | `TestStep.status` for `not_run` / `skipped_by_prereq` |
| plan  | 16043b2 | Plan + retrospective audit checked in |

### Phase E — outer vectors on sub-sequence calls (NEXT)

Tracked externally as **Task #44**. See the Phase E section further
down in this file for files, tests, and the ADR.

**Why deferred:** the ADR question (per-iteration retry vs
per-sub-sequence retry) wants an architectural discussion before
picking a default. Branch left in a clean state so Phase E can be
picked up directly when we decide.

**Resume checklist when you come back:**

1. Re-read the Phase E subsection of this plan.
2. Decide the ADR (per-iteration default, per-call override flag on
   the `sequence:` step — that's the current leaning).
3. Implement the two file-touches under Phase E.
4. Close Task #44.

---

## Context

`sequence.yaml` is the single source of truth for the test plan. Every field
needed — prerequisites (`skip_on`), outer vectors, per-step aliases, limits,
retry, `raise_on_fail` — is already in the `TestStepConfig` Pydantic model at
`litmus/config/test_config.py:550-605`. `load_sequence()` at
`litmus/store.py:473` parses YAML into that model correctly.

The problem is not the authored model. The problem is **expansion**: the code
that walks a `TestSequenceConfig` to produce the runtime test list throws
away hierarchy and fails to propagate per-step config into sub-sequences.
There are two walkers today, they disagree with each other, and both are
broken:

1. **`_expand_sequence`** at `litmus/api/runner.py:47-77` — recursive, but
   flattens output to `list[str]` of pytest node IDs. Every step field
   except `test`/`sequence` is discarded. Used by the REST API.
2. **`_load_step_aliases_and_configs`** at `litmus/execution/plugin.py:321-360`
   — walks `seq.steps` **one level deep**, skips any step where `step.test`
   is None (so `sequence:` references contribute nothing), and keys config
   by the `step.test` node-id string. Only 5 of the authored keys are
   propagated (`vectors`, `limits`, `mocks`, `retry`, `raise_on_fail`);
   `skip_on` is in the schema but not in this list, so the `litmus_skip_on`
   marker checked at `plugin.py:1746-1761` is never applied. Dead plumbing.

Users invoke `pytest` directly — always. `pytest --sequence=<name>` (pinned
by `addopts` in the starter's `pyproject.toml`) selects a sequence. The
plugin loads it during `pytest_configure`. There is no `litmus run` CLI in
the user flow; `api/runner.py` is only a thin programmatic entry for MCP /
HTTP callers, and it too just invokes pytest.

This plan fixes the expansion step so (a) hierarchy is retained,
(b) per-call-site context is computed correctly, (c) every authored field
in `TestStepConfig` flows through to runtime, and (d) `step_path` /
`parent_path` on `TestStep` get populated with real values instead of `""`.

**Meets the user's 7 requirements (2026-04-19):**
1. Sub-sequences are already composable in `TestStepConfig.sequence` — just
   stop discarding them during expansion.
2. Sub-sequence call = caller step with its own outcome — add group step
   rows that wrap descendants.
3. Vectors already allowed on `sequence:` steps in the schema — expand them
   during the walk.
4. Fail-fast propagation — `raise_on_fail` already on `TestStepConfig`;
   wire it to parent outcome escalation.
5. `skip_on` already in the schema — fix the config propagation bug so it
   actually reaches the runtime check.
6. Planned position (depth-first index stamped during walk) vs execution
   order (pytest + retries).
7. Sequence identity (walk-time) + code identity (already on `TestStep`
   from `pytest.Item` — `node_id`, `file`, `function`, `module`).

---

## Preserved from 0.1.0 plan — move to memory on plan approval

Prior plan shipped most scope in commits `a8154c3` + `0fe8bcf` (project_name,
UX bugs, version management, GoldStore medallion, release gates). Three
items remain — **not blockers for this work**:

- **Step 8 — MCP dry run.** `litmus mcp serve`, connect, list tools,
  invoke one. Verification only, no code changes.
- **Step 9 — Optional extras.** Install two of `[stdf]` / `[hdf5]` /
  `[grafana]` in a clean venv, confirm gated features work and
  missing-dep errors are clean.
- **Step 10 — Docs alignment pass.** Walk `docs/` page-by-page, flag
  drift versus current CLI / YAML shape. Produce a list, no rewrite.

On plan approval, move to `project_zero_one_zero_remaining.md` memory file.

---

## Design

### 1. One recursive walker. `ResolvedStep` tree as output.

Delete `_expand_sequence` at `api/runner.py:47` and the body of
`_load_step_aliases_and_configs` at `plugin.py:321-360`. Replace with a
single walker in `litmus/execution/plan.py` (new):

```python
class ResolvedStep(BaseModel):
    """A TestStepConfig resolved for one specific call-site at runtime.
    The authored config stays in `step_config`; runtime-stamped fields
    describe where this call-site sits in the plan."""

    planned_id: str                    # uuid, stable per call-site
    planned_index: tuple[int, ...]     # depth-first position: (0, 2, 1)
    step_path: str                     # "/" joined ids: "root/warmup/test_voltage"
    sequence_lineage: list[str]        # ancestor sequence ids: ["root", "warmup"]
    repetition_index: int              # 0-based; >0 when same sub-seq called twice
    outer_vectors: dict[str, Any]      # resolved outer-loop values (from step.vectors
                                       # on a parent `sequence:` step)
    step_config: TestStepConfig        # the authored step — single source of truth
    children: list["ResolvedStep"]     # empty for `test:` leaves, populated for
                                       # `sequence:` call-sites after inlining
```

`ResolvedStep` is not a replacement for `TestStepConfig` — it **wraps** one.
Every authored field (`aliases`, `vectors`, `limits`, `mocks`, `retry`,
`raise_on_fail`, `skip_on`, `limit_ref`, …) is accessed via
`resolved.step_config.X`. Runtime adds identity + position.

`build_plan(seq: TestSequenceConfig, loader) -> ResolvedStep` walks the
sequence recursively:

- For a `test:` step, emit one leaf `ResolvedStep`.
- For a `sequence:` step, load the sub-sequence, recurse, and emit a
  `ResolvedStep` with `children` populated. If the step has `vectors:`,
  clone the resolved subtree N times (one per vector combination), each
  clone stamping `outer_vectors` on every descendant leaf.
- If the same `sequence:` id appears multiple times in a parent's steps,
  each call gets a distinct `planned_id` and `repetition_index=0, 1, …`.
- Cycle detection via `visited` set, same as today's `_expand_sequence`.
- Compile `skip_on: ["step_id", ...]` yaml references into
  `planned_id`s of the referenced call-sites (resolved against the same
  walk). Replaces today's string-based skip matching at `plugin.py:1754-1760`.

### 2. Plugin owns plan construction. Stash on `config.stash`.

`pytest_configure` at `litmus/execution/plugin.py`:

- If `--sequence` option set → call `build_plan(load_sequence(...), ...)`.
- If not → defer to `pytest_collection_modifyitems` and synthesize a flat
  `ResolvedStep` tree from the collected items: one leaf per item,
  `sequence_lineage=[]`, `step_path=f"/{item.name}"`, `planned_index=(i,)`,
  `outer_vectors={}`. `step_config` is a minimal `TestStepConfig` with just
  `id=item.name`, `test=item.nodeid`. Bare pytest output stays byte-
  identical to today except `step_path` and `planned_index` are now
  populated with trivial values.

Stash the root tree on `config.stash[PLAN_ROOT_KEY]`.

### 3. Per-call-site config keyed by `planned_id`, not node-id string.

Today `_load_step_aliases_and_configs` returns dicts keyed by `step.test`
(the node-id string). Two call-sites of the same test → one key → only one
config wins.

Replace with: during plan build, attach `planned_id` to each leaf. At
collection time, `pytest_collection_modifyitems` walks the plan tree and
matches each leaf to exactly one pytest `Item`. When a leaf's node-id
appears in multiple leaves (same test in two sub-sequences),
`pytest_generate_tests` synthesizes a parametrize dimension
(`__litmus_callsite__` = `planned_id`) so pytest produces one item per
call-site. The `ResolvedStep` gets stashed on `item.stash[RESOLVED_STEP_KEY]`.

Downstream code (`pytest_runtest_setup` at `plugin.py:1724`, alias injection,
limit resolution) reads from the stashed `ResolvedStep` — direct object
access, no fuzzy substring matching. **Delete the matcher at
`plugin.py:1724-1735`.**

### 4. Populate `TestStep.step_path` and `parent_path`.

`TestStep` already has these fields (`data/models.py:219-268`). They're
always `""` today because expansion flattens hierarchy. After this change:

- `TestStep.step_path = resolved.step_path` (e.g. `"root/warmup/test_voltage"`).
- `TestStep.parent_path = "/".join(resolved.step_path.split("/")[:-1])`.

No schema change; just populate what's already there. The logger passes
`ResolvedStep` fields through when building the row.

### 5. Sub-sequence group steps with aggregated outcome.

For each non-leaf `ResolvedStep` (a `sequence:` call-site), the plugin
opens a group step at the start of its first descendant and closes it at
the end of the last. The group's `TestStep` row:

- Gets the group's `planned_id`, `step_path` = the sub-sequence call-site's
  path.
- `outcome` = escalation across descendant outcomes (ERROR > FAIL > PASS).
- `started_at` / `ended_at` from first-start and last-end.
- No measurements, no vectors. Pure aggregation row.

Meets requirement #2 without duplicating measurement storage.

### 6. Fix `skip_on` wiring (already in schema, missing one line).

`plugin.py:321-360` propagates 5 config keys. Add `skip_on`. The existing
marker check at `plugin.py:1746-1761` then works correctly — and now it
checks resolved `planned_id`s (from §1) instead of substring-matching step
id strings against outcome keys (line 1758-1760 loop). Delete that fallback.

### 7. Outer vectors on sub-sequence calls (schema allows, runner ignores).

`TestStepConfig.vectors` is already `list[dict] | dict | None`. Today it's
propagated only for `test:` steps. After §1, `build_plan` also honors it on
`sequence:` steps: clone the resolved subtree per vector combination and
stamp `outer_vectors` on each descendant's `ResolvedStep`. At runtime,
harness merges `outer_vectors` into the test's context inputs so
`context.get_in("temp")` sees outer-loop values uniformly.

### 8. "not_run" vs "skipped_by_prereq" — track what the plan said vs what ran.

Today, filtered-out or unreached tests simply don't produce `TestStep`
rows. Results only show what ran. For replay / filtering UX, the plan is
the source of truth and we want every planned call-site represented.

Add `status: Literal["ran", "not_run", "skipped_by_prereq"]` to `TestStep`
(new field, default `"ran"`). At session end, walk the plan tree and emit
`TestStep` rows (with no timestamps / measurements) for any `ResolvedStep`
not already logged. Status distinguishes:

- `"ran"` — logged during execution.
- `"skipped_by_prereq"` — a prerequisite failed; fixtures may have
  partially run (pytest's skip rules).
- `"not_run"` — never reached (filtered by `-k`/`-m`, prior fatal error).

User rationale (2026-04-19): "skipped" implies processed. A test filtered
out by `-k` before setup ran is more accurately "not_run".

### Code identity

Requirement #7 is already covered by existing fields. `TestStep.node_id`,
`file`, `module`, `function`, `class_name`, `markers` are populated from
`pytest.Item` (see `data/models.py:219-268`). `litmus_version` lives on
`TestRun`. Resolved config is materialized via the existing `in_*` /
limit / alias columns. No new storage needed.

---

## Rollout — 5 phases, each independently mergeable

### Phase A — `ResolvedStep` + `build_plan`
Files:
- `litmus/execution/plan.py` (new): `ResolvedStep`, `build_plan`,
  `build_flat_plan_from_items` (for bare pytest).

Behavior: add the new walker, but don't wire it into the plugin yet.
`_expand_sequence` and `_load_step_aliases_and_configs` stay live. Tests
compare the new walker's output against expected trees for: nested,
repeated sub-seq, outer-vector expansion, cycle detection.

### Phase B — Plugin uses `ResolvedStep`, deletes fuzzy matcher
Files:
- `litmus/execution/plugin.py:267-318` — `_load_sequence_steps` stays.
- `litmus/execution/plugin.py:321-360` — rewrite to walk `ResolvedStep`
  tree, return dict keyed by `planned_id`.
- `litmus/execution/plugin.py` `pytest_configure` — call `build_plan`,
  stash tree on `config.stash[PLAN_ROOT_KEY]`.
- `litmus/execution/plugin.py` `pytest_collection_modifyitems` — if no
  `--sequence`, synthesize flat tree from items; attach `ResolvedStep` to
  each `item.stash[RESOLVED_STEP_KEY]`; reorder items to `planned_index`
  order.
- `litmus/execution/plugin.py` `pytest_generate_tests` — synthesize
  `__litmus_callsite__` parametrize when one node-id appears in multiple
  leaves.
- `litmus/execution/plugin.py:1724-1735` — **delete fuzzy substring
  matcher**. Read from `item.stash[RESOLVED_STEP_KEY]`.
- Fix the `skip_on` omission at line 352: include it in the config dict.

Tests:
- Same test in two sub-sequences produces two runs with different aliases.
- Bare `pytest tests/` still works, `step_path` populated trivially.
- `skip_on` now actually skips descendants.

### Phase C — Populate `step_path` / `parent_path`; group steps — **DONE**

What was built:
- `logger.start_step` now accepts optional `step_path` / `parent_path` kwargs,
  plumbed through from `ResolvedStep` by every caller (`litmus_step` fixture,
  `@litmus_test` decorator via `_step_context`, harness `step()` context mgr).
  Fallback for plan-less callers is `step_path=name, parent_path=""`.
- Removed the auto-close-prior-step behavior in `start_step` (no more `_step_stack`).
  The plan declares hierarchy explicitly; every caller pairs its own start/end.
- Added `sync_groups_for_leaf(leaf, parent_by_id)` + `_open_group` /
  `_close_group` / `close_all_groups` on the logger. Common-prefix diff: close
  everything deeper than the longest open-prefix-equal-to-required, then open
  newcomers outermost-first. `_close_group` aggregates outcome from every
  descendant with matching `step_path` prefix.
- Autouse function-scoped fixture `_litmus_group_sync` (depends on session-scoped
  `litmus_logger`) drives sync on every leaf. `logger.finalize()` closes
  remaining groups. `PARENT_INDEX_KEY` holds the `build_parent_index(plan_root)`
  dict — computed once in `pytest_configure` (sequence path) / `pytest_collection_modifyitems`
  (bare path) and stashed on `config.stash`.
- `_current_step_index` unified: groups and leaves share the same counter so
  each `StepStarted.step_index` is unique (previous bug: groups collided with
  leaves in `ParquetSubscriber._step_starts[idx]`).
- `pytest_runtest_makereport` now propagates pytest call-phase failure onto the
  current `TestStep.outcome` (`current_step_var.get()`) so `litmus_step`-tracked
  tests report `fail` in the step row. Before this, `end_step` would see the
  default `pass` outcome even when the test failed.
- ATML exporter (`litmus/data/exporters/atml.py`): nested `TestGroup` output
  now uses `path_parts[:-1]` for synthetic ancestor containers and caches the
  real step's group element by full `step_path` so later descendants attach to
  the group row (no duplicate containers).

Files touched:
- `litmus/execution/logger.py` (+166 lines)
- `litmus/execution/plugin.py` (+75 lines — imports, PARENT_INDEX_KEY,
  `_current_resolved_step_var`, `_litmus_group_sync`, `_parent_of_path`,
  outcome propagation in makereport, `litmus_step` passes paths)
- `litmus/execution/plan.py` (+19 lines — `build_parent_index`)
- `litmus/execution/decorators.py` (+15 lines — `_step_context` reads resolved)
- `litmus/execution/harness.py` (+17 lines — `step()` populates paths)
- `litmus/data/exporters/atml.py` (+15 lines — nested groups via cache)

Tests: `tests/test_execution/test_plugin_groups.py` — 5 pytester tests:
- `test_bare_pytest_leaf_has_nonempty_step_path`
- `test_sequence_leaf_step_path_has_root_prefix`
- `test_nested_sequence_emits_group_row`
- `test_flat_sequence_emits_no_group_rows`
- `test_group_outcome_escalates_on_descendant_fail`

Regression: 1428 passed / 4 skipped / 2 xfailed. Ruff + pyright clean.

### Phase D — `status` field, not_run / skipped_by_prereq logging — **DONE**

What was built:
- `TestStep.status: Literal["ran", "not_run", "skipped_by_prereq"] = "ran"`
  on `data/models.py`. Orthogonal to `outcome` — `outcome` stays the
  pass/fail/skip/error signal; `status` tracks whether the plan reached
  the step.
- `STEP_SCHEMA` gains a `status: string` column in `data/schemas.py`.
- `StepEnded` event carries `status: str = "ran"`; every emission site in
  `logger.py` (`emit_step_ended`, `end_step`, `_close_group`,
  `record_prereq_skip`) passes through the `TestStep.status` it came from.
- `_row_helpers.build_step_manifest` propagates `step.status` into the
  manifest. `_append_not_started` now sets `status="not_run"` (previously
  only `outcome="not_started"`) for collected-but-never-executed items,
  and reads `step_path` off the `CollectedItem` so filtered items still
  show their planned location.
- `ParquetSubscriber._build_step_results_from_events` reads
  `end.status` (default `"ran"`) and writes it alongside the existing
  outcome column. `_write_steps_parquet` defaults to `"ran"` for safety
  on replay of pre-Phase-D event logs.
- New `TestRunLogger.record_prereq_skip(resolved, reason, node_id=...)`
  method — emits a TestStep + StepStarted/StepEnded pair with
  `outcome=Outcome.SKIP` and `status="skipped_by_prereq"`. Called from
  `plugin.py`'s `pytest_runtest_setup` step-config `skip_on` branch
  before `pytest.skip(...)`, so the resulting row lands in parquet with
  the correct status rather than being swallowed as a test-level skip
  event that never reaches the step manifest.

Files touched:
- `litmus/data/models.py` — `Literal` import; `TestStep.status` field.
- `litmus/data/schemas.py` — `status` column in `STEP_SCHEMA`.
- `litmus/data/events.py` — `status` on `StepEnded`.
- `litmus/data/backends/_row_helpers.py` — manifest + not_started passthrough.
- `litmus/data/backends/parquet.py` — event→manifest + parquet row build.
- `litmus/execution/logger.py` — `Outcome` import; status on every
  `StepEnded` emission; `record_prereq_skip` method (+~60 lines).
- `litmus/execution/plugin.py` — `get_current_logger` import; skip_on
  wire-up in `pytest_runtest_setup`.

Tests: `tests/test_execution/test_plugin_status.py` — 2 pytester tests:
- `test_filtered_test_has_status_not_run` — `-k` deselects a collected
  test; row shows `status="not_run"` / `outcome="not_started"`.
- `test_skip_on_dep_fail_emits_skipped_by_prereq` — sequence with
  `skip_on: [one]` cascades a prereq failure into
  `status="skipped_by_prereq"` / `outcome="skip"` on the dependent step.

Regression: 1430 passed / 4 skipped / 2 xfailed. Ruff + pyright clean.

### Phase E — Outer vectors on sub-sequence calls
Files:
- `litmus/execution/plan.py` — `build_plan` applies outer-vector expansion
  at `sequence:` steps.
- `litmus/execution/harness.py:1091-1148` — merge `resolved.outer_vectors`
  into the test's context input dict before the test body runs.

Tests: `sequence:` step with `vectors: {temp: [25, 55]}` produces 2×
descendant runs, each with `in_temp` populated in parquet.

### ADR (decide during Phase E)
If a sub-sequence is called with outer vector `temp=[25,55,85]` and the
`temp=55` iteration fails, retry just that iteration (matches inner-vector
retry) or retry the whole sub-sequence? Default: per-iteration. Per-call
override via an explicit flag on the `sequence:` step.

---

## Files touched

| File | Phase | Role |
|------|-------|------|
| `litmus/execution/plan.py` (new) | A | `ResolvedStep` model + `build_plan` + `build_flat_plan_from_items` |
| `litmus/execution/plugin.py:267-360` | B | Plugin reads / walks `ResolvedStep` tree; fix `skip_on` propagation |
| `litmus/execution/plugin.py:1724-1735` | B | Delete fuzzy matcher; read `item.stash[RESOLVED_STEP_KEY]` |
| `litmus/execution/plugin.py` (hooks) | B | `pytest_configure`, `pytest_generate_tests`, `pytest_collection_modifyitems` |
| `litmus/execution/plugin.py:1746-1761` | B+D | Use `planned_id`s for prereq; set `status="skipped_by_prereq"` |
| `litmus/execution/plugin.py` (sessionfinish) | D | Emit rows for unexecuted call-sites |
| `litmus/execution/logger.py:371-432` | C | Populate `step_path` / `parent_path`; group steps |
| `litmus/execution/harness.py:1091-1148` | E | Merge `outer_vectors` into context inputs |
| `litmus/data/models.py:219-268` | D | Add `TestStep.status` field |
| `litmus/data/schemas.py:115-171` | D | Add `status` column to parquet schema |
| `litmus/api/runner.py:47-77` | B | Delete `_expand_sequence`, use `build_plan` for REST listing |
| `litmus/data/exporters/atml.py:273-298` | C | Use `step_path` / `sequence_lineage` for nested TestGroup output |

## Verification

- **Phase A unit:** `build_plan` on `tests/fixtures/nested_sequence.yaml`
  produces the expected tree. Covers: nested, repeated sub-seq, outer
  vectors, cycle detection.
- **Phase B integration:**
  - `pytest --sequence=example` in starter produces byte-equivalent rows
    to today plus populated `step_path`, `parent_path`, new per-step
    config (including `skip_on`).
  - Bare `pytest tests/` unchanged behavior.
  - Same test referenced in two sub-sequences → two rows with distinct
    `step_path` and different aliases.
- **Phase C integration:** nested sequence produces group rows with
  escalated outcome; flat sequence produces no group rows.
- **Phase D integration:** `-k` filter excludes a test → `status="not_run"`
  row exists; failed `skip_on` prereq cascades `skipped_by_prereq`.
- **Phase E integration:** `sequence:` step with outer vectors →
  descendants appear N× with `in_*` populated per combination.
- **Regression:** today's starter + existing test suite must pass with
  zero changes except the expected new column values.
- `uvx ruff check` + `uvx pyright` clean.
- `pytest -x -q` passes.

## Decisions locked

1. **`TestStepConfig` is the single authored model.** `ResolvedStep`
   wraps it for runtime; does not duplicate it.
2. **One walker, not two.** `build_plan` subsumes both `_expand_sequence`
   and the current plugin's partial walk.
3. **Per-call-site config keys on `planned_id`.** No more fuzzy node-id
   substring matching.
4. **`skip_on` was always in the schema** — just fix the propagation bug
   (missing from the 5-key list at `plugin.py:352`).
5. **Outer vectors on `sequence:` are first-class** — schema already
   promised this; expansion now honors it.
6. **Bare `pytest` is the primary entry path.** `--sequence` is an
   optional modifier; `addopts` in the starter pins it so users don't
   type it. No `litmus run`.
7. **`step_path` / `parent_path` get populated** — no schema change,
   just stop leaving them empty.
8. **`status="ran"|"not_run"|"skipped_by_prereq"`** — plan is always
   fully represented in results; absence of a row becomes presence of a
   row with status.
