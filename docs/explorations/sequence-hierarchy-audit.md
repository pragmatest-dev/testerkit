# Silent Implementation Decisions Audit — Phases A–D

Companion to `golden-booping-treasure.md`. Catalogs decisions made during
implementation that were NOT in the approved plan text and NOT surfaced
in design review — i.e., silent judgment calls.

> **RESUME MARKER (2026-04-21):** Paused mid-walkthrough at **B6**.
> **B6 is open — awaiting user decision** between (a) accept + add
> `_finalize_plan(config, plan_root)` helper to consolidate the two
> `build_parent_index` sites (sequence mode and bare mode), or (b)
> accept as-is.
>
> **Completed rows:** A1–A11 all ✓, B1–B5 ✓, B8 ✓ (from prior session).
>
> **Pending rows:** B6 (awaiting decision), B7, C1–C10, D1–D6.
>
> **After the table:** final coherence review across all resolutions,
> future threads, and design principles — ensure they work together
> without contradictions.

**Columns:**
- **#** — ID for reference
- **Dev** — deviation from plan text: `Y` / `N` / `⚠` (ambiguous)
- **Alignment** — does the decision fit the current design
- **OE** — over-engineered: `Y` / `N` / `↓` (under-engineered / missing)
- **Processed** — ` ` pending, `✓` discussed & accepted, `✗` walk-back
  pending, `→` deferred, `?` awaiting user input
- **Resolution** — filled in as we walk through

---

## Combined Decisions Table

| # | Decision | Dev | Alignment | OE | Processed | Resolution |
|---|----------|-----|-----------|----|-----------|------------|
| A1 | `planned_id = str(uuid4())` fresh each walk | ⚠ | In-memory only; never logged | N | ✓ | Accept — `planned_id` never leaves process; `step_path` is the cross-run identity |
| A2 | `step_config: TestStepConfig \| None` (optional) | Y | Enables synthetic root | N | ✓ | Accept — `None` only marks the synthetic root wrapper; two small guards. Future thread: root could carry its own `step_config` symmetrically with sub-sequence calls (see Future threads #1) |
| A3 | `sync:` steps as first-class leaves | Y | Aligns with schema but unused | ⚠ | ✓ | **Walk back** — remove `sync:` / `timeout:` from `TestStepConfig`; remove sync branch from `is_leaf`; drop B7 exclusion; remove sync step from demo YAML. Fixture-driven sync (`sync.wait()` in test bodies) stays — it's the only real implementation. Plan-walker-driven sync is a real future feature (barrier at step boundary, tests stay sync-ignorant) but hasn't been built — see Future thread #2. Re-add deliberately when we wire it. |
| A4 | Root `step_path=seq.id` (full) vs `""` (flat) | Y | Asymmetric | Y | ✓ | **Walk back via file-hierarchy synthesis.** Drop `build_flat_plan_from_items`'s one-level-flat approach; synthesize bare-mode tree from pytest collection hierarchy (dir → file → class → test becomes real ResolvedStep nesting). Resolves the node-id-as-step_path collision, eliminates bare/sequence asymmetry, and unifies downstream processing on one plan shape. Backed by the "installed means active" design principle below. **Signature evolution (A7):** when this work lands, widen `build_flat_plan_from_items` via a purpose-built DTO (`list[CollectedNode]` with file / class / function / markers) — do NOT leak `pytest.Item` into `plan.py`. Rename accordingly (e.g. `build_plan_from_collection`). |
| A5 | `warnings.warn(stacklevel=3)` on unresolved `skip_on` | Y | Safer than error | N | ✓ | **Raise, not warn.** Hardware-test principle: catch errors in dev, not production. Warnings can be ignored; a typo silently drops a prereq, and the expensive/dependent test runs anyway — results look normal. Replace `warnings.warn(...)` with a `ConfigurationError` (or `ValueError`) naming the bad id, the owning step, and valid sibling ids. Drop `stacklevel=3`. Also see Future thread #5 — the `skip_on` concept itself is under reconsideration. |
| A6 | `skip_on` ref → all matching `planned_id`s after vector expansion | Y | Intuitive | N | ✓ | Accept — **any-fail → skip** is the right default for hardware test. Conservative: a single failing iteration of a prereq usually indicates a real problem, and an expensive/dependent test shouldn't run. Doc comment (`plan.py:227-230`) states the semantics clearly, which is good. Noted in Future thread #5 that `requires:` should inherit any-fail unless explicitly overridden. |
| A7 | `build_flat_plan_from_items(list[str])` not `list[Item]` | Y | Simpler | ↓ | ✓ | Accept narrow signature. Keeps `plan.py` free of pytest coupling; unit-testable with bare strings. When A4's file-hierarchy walk-back lands, widen via a purpose-built DTO (`list[CollectedNode]` with file/class/function/markers) — not by leaking `pytest.Item` into `plan.py`. See A4 note. |
| A8 | `repetition_index` keyed on `step.id` | Y | Works | N | ✓ | **Validate unique sibling ids + delete `repetition_index`.** (1) Add validator on `TestSequenceConfig` that rejects duplicate step ids under the same parent — authoring-time error, matches A5's "catch in dev" principle. (2) Delete `repetition_index` from `ResolvedStep` (no runtime consumer). Retries are already covered by `TestVector.attempt`; vector iterations by `TestVector.index`; authored repetitions are either different-id (step_path disambiguates) or now-invalid (validator rejects). Picks strict authoring over position-encoding in step_path (option b). Start constrained; loosen later if a real use case appears. See "Constraints are easy to remove" design principle. |
| A9 | Vector iterations increment sibling slot in `planned_index` | Y | Natural | N | ✓ | **Accept flat expansion + wire `planned_index` into the sort.** Vector iterations of a `sequence:` step occupy sibling slots `(1,), (2,), (3,)` rather than nesting as `(1,0), (1,1), (1,2)` — both sort correctly lexicographically; flat is simpler. **But** `planned_index` currently has no runtime consumer — fix by replacing `_plan_order_key`'s dict-based lookup in `pytest_collection_modifyitems` with a direct tuple sort on `item.stash[RESOLVED_STEP_KEY].planned_index`. Gives the field a real consumer, simplifies the sort, honors plan requirement #6. When A4's file-hierarchy walk-back lands, `planned_index` becomes the authoring-order source of truth. |
| A10 | `_materialize_vectors` accepts `BaseModel` via `model_dump` | Y | Schema doesn't promise | Y | ✓ | **Delete the `BaseModel` branch.** `TestStepConfig.vectors: list[dict] \| dict \| None` doesn't accept Pydantic models — the branch is dead defensive code. Walks toward the schema the code actually enforces. See Future thread #6 for the deliberate unification path (bigger design). Independent Phase E ADR captured: sequence-outer vs test-inner vector merge direction. |
| A11 | `is_leaf` / `is_group` / `walk()` / `leaves()` methods | Y | Heavily used by plugin | N | ✓ | **Keep all four.** `leaves()` has 5 runtime consumers. `walk()` is a small public helper (ATML / result-tree walking will use it). `is_leaf` / `is_group` are cheap semantic predicates that document the plan-shape vocabulary; `is_group` gets a natural UI consumer once sub-sequence rendering lands. **Simplify `is_leaf` when A3 lands** — drop the `sync:` branch, reducing to `self.step_config.test is not None`. |
| B1 | `_expand_sequence` kept as delegator | Y | Dead wrapper | Y | ✓ | **Rename, keep the helper.** Method does earn its keep (narrows pytest collection, crosses the subprocess boundary for REST API runs), but the "expand" name is a leftover from the old flattening walker and invites readers to think there's a second walker. Rename to `_collect_test_node_ids_for_sequence` (or similar); update docstring to state the real job: plan-leaves → pytest command-line targets. |
| B2 | `__litmus_callsite__` indirect parametrize + autouse fixture | Y | Works | ⚠ | ✓ | **Accept — not a deviation.** Plan text explicitly named this mechanism. The `indirect=True` + autouse-fixture combo is the standard pytest idiom for "add a parametrize dimension without forcing the test function to declare it as an argument" — no cleaner alternative exists. Good touches already shipped: defensive `RuntimeError` on invariant failure (matches A5), dunder-prefix signals "don't touch," readable param IDs from `step_path`. `⚠` Alignment is fair — new readers need the docstrings — but nothing to walk back. |
| B3 | Unmatched items sort to end | Y | Silent fallback | N | ✓ | **Walk back — sequence is a whitelist.** Under `--sequence=X`, the sequence defines *exactly* which tests run; pytest's default rglob is a collection source, not the authoritative test list. Replace sort-to-end with **deselect**: `config.hook.pytest_deselected(items=unmatched)` + remove from `items`. Strict — CLI-named extras also deselected (add to the sequence or don't run it; matches "constraints are easy to remove"). In bare mode, no change — all collected items have a `ResolvedStep` from `build_flat_plan_from_items`. See Future thread #8. |
| B4 | `zip(items, children, strict=False)` for flat-plan attach | Y | Assumes order; `strict=False` hides mismatches | ⚠ | ✓ | **Flip `strict=False` → `strict=True`.** By construction `len(plan_root.children) == len(items)` (the plan was built from those items moments earlier); silent truncation would hide a bug. Stopgap only — whole pattern gets rewritten when A4's file-hierarchy synthesis lands. |
| B5 | `base_nodeid = nodeid.split("[")[0]` | Y | Necessary for split items | N | ✓ | **Accept.** Standard pytest-plugin idiom for stripping parametrize brackets. Handles user `@parametrize`, `__litmus_callsite__` split, and combinations. Theoretical fragility (`[` in filename) isn't realistic. Optional micro-nit: `.partition("[")[0]` reads slightly cleaner but not worth changing on its own. |
| B6 | `PARENT_INDEX_KEY` stash (really for Phase C) | Y | Phase-C leak into Phase B | N | | |
| B7 | `_index_test_leaves_by_nodeid` excludes `sync:` | Y | Consistent with A3 | N | | |
| B8 | `pytest_configure` for `--sequence`, `modifyitems` for bare | N | On plan | N | ✓ | No deviation |
| C1 | Unified `_current_step_index` across groups + leaves | Y | Required for `ParquetSubscriber` idx mapping | N | | Bug fix, not a feature decision |
| C2 | `pytest_runtest_makereport` writes `Outcome.FAIL` onto current step | Y | Required for group escalation to see fail | N | | Bug fix presented as implementation |
| C3 | `_litmus_group_sync` autouse fn-scoped fixture | Y | Works | ⚠ | | Hook might be simpler |
| C4 | ATML exporter caches group elements by full `step_path` | Y | Works | ⚠ | | Non-trivial cache lifecycle |
| C5 | Common-prefix diff in `sync_groups_for_leaf` | Y | Correct algorithm | N | | |
| C6 | Removed `_step_stack` auto-close-prior-step | Y | Plan-driven close only | ↓ | | Good simplification |
| C7 | Plan-less fallback: `step_path=name` | Y | Tests without logger still work | N | | |
| C8 | Group outcome escalates across full `step_path` prefix | Y | Matches plan intent | N | | |
| C9 | None-guard on `litmus_logger` in group sync fixture | Y | Accommodates no-logger tests | ⚠ | | Masks setup bugs |
| C10 | `PARENT_INDEX_KEY` computed once, cached | Y | Perf optimization | N | | |
| D1 | `status` as new column next to `outcome` | N | Two columns carrying overlapping signal | Y | | Plan text said add field, but redundant with outcome |
| D2 | Reused `_append_not_started` vs plan's `sessionfinish` tree walk | Y | Misses never-collected sub-sequence call-sites | ↓ | | Plan was more ambitious; shipped shortcut |
| D3 | Only wired `record_prereq_skip` into step-config branch, not marker branch | Y | Marker path has no ResolvedStep | N | | Real gap for marker-based skips |
| D4 | `record_prereq_skip` emits both `StepStarted` + `StepEnded` | Y | Matches existing event flow | ⚠ | | One event might suffice |
| D5 | `status="ran"` default at 4+ layers | Y | Safety default for legacy readers | Y | | Scattered defaults |
| D6 | `_append_not_started` reads `ci.get("step_path")` | Y | `CollectedItem.step_path` isn't populated anywhere | ↓ | | Hook into a future field |

---

## Themes

1. **Bug-discoveries silently reclassified as implementation.** C1 and C2
   were design bugs surfaced during implementation (step_index collision,
   outcome-propagation gap) that got fixed in-place instead of escalated
   for discussion.

2. **Plan deletions ignored.** B1 is the cleanest example — plan said
   "Delete," I shipped a delegator. A10 adds speculative `BaseModel`
   support the schema doesn't promise.

3. **Plan ambitions downgraded to shortcuts.** D2 is the loudest: plan
   called for a `pytest_sessionfinish` walk of the `ResolvedStep` tree
   to guarantee every planned call-site is represented. I reused
   `_append_not_started` (walks `collected_items`), which misses
   sub-sequence call-sites never collected as pytest items. D6 and D3 are
   similar — partial hookups that *look* complete.

4. **Silent mechanism choices.** Plan named concepts ("synthesize a
   parametrize dimension," "plugin opens/closes groups") but left
   mechanism open. I picked autouse fixtures (B2, C3), cache strategies
   (C4), diff algorithms (C5) without flagging the choice.

5. **"Just in case" safety layering.** A10 (BaseModel fallback), A5
   (stacklevel=3), C7 (plan-less fallback), C9 (None-guard), D5 (defaults
   at every layer). Each individually small; collectively they mask
   contract boundaries.

6. **Asymmetry and inconsistency without justification.** A4, A3 vs B7,
   B6 — residue of implementing in-order without revisiting earlier
   choices.

7. **Redundant state.** D1 (status + outcome) and D5 (status default
   layering) multiply places holding the same signal. Strongest
   over-engineering signal.

---

## Design conversation notes (2026-04-20)

Insights surfaced while walking A1, before moving to A2:

1. **`planned_id` is in-process only** — never logged, never written to parquet,
   never crosses the plugin boundary. The cross-run identity is `step_path`.
   Resolves A1.

2. **`modifyitems` reorder + `planned_index` is load-bearing twice over.**
   Phase B added it to handle duplicate call-sites (same node-id in two
   sub-sequences). That same depth-first `planned_index` tuple is what would
   make a future **vectors-as-parametrize** direction work — outer-loop
   sequence semantics require a reorder, and we already have one. Keep this
   hook; it's foundational.

3. **Parametrize as *input channel* to Context, not replacement.** Pytest
   parametrize, Litmus vectors, and outer-sequence vectors can all feed the
   same `Context.inputs` dict via different front doors. Progressive adoption
   story: `@pytest.mark.parametrize("temp", ...)` → `@litmus_test` with YAML
   vectors → sub-sequence outer vectors. Same `context.get_in("temp")`
   interface throughout.

4. **Fixture / plugin / harness split is correct as-is.**
   - **Plugin hooks** own collection/lifecycle cross-cuts (plan build,
     modifyitems reorder, generate_tests callsite split, makereport
     propagation, sessionfinish not_run emission).
   - **Fixtures** own static scoped providers (logger, instruments, dut,
     pins, configs, run_context).
   - **Harness** owns per-test iteration (vector loop, retry, measurement
     collection) because pytest fixtures are one-shot per item.
   - **The `context` sentinel** is the seam between pytest's one-shot
     dependency graph and Litmus's re-entrant iteration. It's not a smell;
     it's the handoff point. It goes away cleanly *if and only if* vectors
     become pytest items.

5. **Phase B design confirmed conceptually.** The `ResolvedStep` tree +
   `planned_index` walk + `modifyitems` reorder + `item.stash` attach is
   the right foundation. It generalizes from "fix duplicate call-sites" to
   "support progressive adoption of parametrize/vectors." Independent of
   whether Phase E or the parametrize direction ships next.

6. **Sequence nesting has outer-loop semantics.** When a sequence has
   outer vectors `[v1, v2, v3]`, the whole sequence iterates N times —
   NOT each step N times before moving to the next. Pytest's default
   parametrize order is the opposite; our `planned_index` reorder fixes
   it. Same mechanism handles arbitrary nesting depth.

---

## Design principle: "installed means active"

Pin this down because it resolves several audit items (A4, B-series
bare-mode code paths) at once and will likely come up again:

**If `litmus` is installed, all pytest runs are litmus runs.** There is
no "raw pytest" mode that bypasses the plan tree. A user who installs
the plugin has opted into litmus semantics — plan tree, step_path,
group rows, `status`, etc. — regardless of whether they author a
sequence YAML.

This matches how most pytest plugins operate (pytest-django,
pytest-asyncio, pytest-cov — install them, they touch everything).

Consequences that follow from this principle:

1. **No "bare mode" as a degenerate case.** What we called bare mode
   becomes "pytest-collected plan tree" — same `ResolvedStep` shape
   as sequence mode, sourced from pytest's own collection hierarchy
   (dir → file → class → test) instead of authored YAML. Drives the
   A4 resolution.

2. **One downstream processing path.** Logger, group sync, ATML
   exporter, parquet schema — all already handle `ResolvedStep`
   trees. Bare mode becomes a supplier of such trees, not a second
   code path.

3. **Progressive adoption is additive, not modal.** Plain pytest test
   → `@pytest.mark.parametrize` → `@litmus_test` → authored sequence
   YAML. Each layer adds capability on the same underlying tree
   model. No mode boundaries.

4. **No "don't touch my pytest" opt-out.** If you want that, you
   don't install litmus. We should not carry special bypass code or
   a "minimal disruption" knob.

Companion to Future Thread #4 — once bare mode synthesizes a
hierarchical tree from pytest collection, a project-defaulted
sequence becomes *an authored override* of the synthesized tree, not
an "in-between" mode.

---

## Design principle: "constraints are easy to remove, not add"

Applies across the project, not just this branch.

**Start strict. Loosen on real need.** When a design choice is between
(a) forbidding a thing until a use case arises and (b) allowing it up
front with a workaround for collisions, choose (a). Constraints can
always be relaxed later by (i) removing the validator, (ii) adding
behavior around the previously-forbidden case. Going the other
direction — tightening after shipping — breaks every authoring
pattern that leaned on the loose behavior, including patterns the
designers didn't intend to endorse.

Surfaced during A8 (duplicate sibling step ids): we chose to validate
uniqueness rather than invent a disambiguator like position-encoded
step_paths or a live `repetition_index`. If an authoring pattern
eventually demands "run this step N times in a row as siblings," we
add a `count:` field or lift the uniqueness rule deliberately. We
don't pre-accommodate the pattern today.

Related prior examples in the codebase:
- Step-id collision was tolerated silently (today's behavior) — this
  principle says: make it an error.
- `skip_on` warn-on-unresolved (A5) — same instinct; we chose to
  raise.

Corollary: **make the error loud and informative.** A constraint that
fails with a cryptic message is worse than a missing constraint. When
we reject a configuration, name the thing, name the owner, name the
fix.

---

## Future design threads (not this branch)

Architectural openings surfaced during the audit walkthrough. Captured so
they aren't re-discovered cold later; none are in scope for the current
branch.

### 1. Symmetric sequence calling — root gets `step_config` too

Today's asymmetry:

- A **sub-sequence call** (`sequence:` step) carries a `TestStepConfig`
  that can declare `vectors`, `limits`, `mocks`, `retry`, `skip_on`,
  aliases — and those propagate down into the sub-tree as outer context.
- The **root sequence** has no such config. It's just a list of steps.
  Nothing at the top can vectorize the whole plan or inject declared
  inputs into descendants.

That's incoherent: a sequence *called as a step* is more powerful than
a sequence *invoked at the root*. The two should be the same shape.

The natural fix: the root node carries a `TestStepConfig` of its own —
either defaulted to `TestStepConfig(id=sequence.id, sequence=sequence.id)`
or, better, authored alongside the run invocation (`pytest --sequence=root
--input temp=55` or a small run-config file). Then:

- Outer vectors at the root iterate the whole plan — "run the entire
  sequence at 25°C, then at 55°C, then at 85°C" becomes a root-level
  `vectors:` declaration instead of wrapping the root sequence in a
  parent sequence just to add vectors.
- Declared inputs (from a future "sequence-as-callable interface")
  become root-level arguments. Sequences become real callables with
  typed interfaces.
- The runtime representation unifies: every plan layer is a
  `TestStepConfig` + its resolved context. No "root is special" code
  paths.

What's blocking it: nothing architecturally. Schema already allows
`TestStepConfig` to carry `sequence:` + `vectors:` + declared inputs;
we just need a surface (CLI flag, run-config YAML, or a REST payload)
to author the root invocation. A2's shipped Optional is fine for now —
we remove it the day we give the root a real `step_config`.

### 2. `sync:` YAML step — barrier at a step boundary

Schema shape exists in `TestStepConfig` (`test: | sequence: | sync:`),
but the plan walker does nothing with sync leaves; coordination is
driven entirely by the `sync` fixture called inside test bodies.

**Key framing**: `SyncPoint.wait(name)` is an N-party barrier — emit
SyncArrived, block on SyncRelease when all active slots arrive. Both
the YAML step and the in-test `sync.wait()` would use the same
primitive. They differ only in **authorship location**:
- **In-test**: can land anywhere in a function body (mid-test barriers).
- **YAML**: sits between two steps (step-boundary barriers).

YAML form is an **ergonomic shortcut** so tests can stay sync-ignorant
while still participating in step-boundary coordination. That matches
the original motivation (2026-03-14, `dc0c255`): "tests shouldn't have
to be rewritten for multi-DUT." Today, tests still have to opt in with
the `sync` fixture. Building the YAML form would actually deliver on
that.

Wiring would be small: walker encounters a sync leaf → plugin calls
`get_sync(event_store).wait(name, timeout)` at that plan position →
continue. Test-body sync stays available for mid-test cases.

A3 walks back the unwired schema for now, to be re-added deliberately
if/when we build it.

### 3. Barriers vs locks — distinct primitives, don't rebrand

`SyncPoint` / `SyncCoordinator` is a **barrier** (N-party rendezvous).
If we ever need a **lock** (mutex over a shared resource — e.g. a
switch matrix, a single-instance instrument, a shared bus available
to only one slot at a time), it's a separate primitive with a
separate API: `SharedResource.acquire(name)` / `release(name)`,
queue-and-release semantics.

Note — instrument **locks already exist** at a coarser granularity:
`litmus/instruments/locks.py` holds OS-level `filelock`s per physical
address (`GPIB::16::INSTR`), acquired at `InstrumentPool.acquire(role)`
for the whole session and released on `release_all()`. Prevents two
sessions from connecting to the same physical instrument
simultaneously. Also used by `RouteManager` when activating routes.
Single-machine only; cross-machine coordination is future work.

That's **session-scoped exclusive ownership**, not in-run turn-taking.
Fine-grained "slot A measures, releases; slot B measures, releases"
would be a different primitive layered on top. No such primitive
exists today; no known need for one yet.

### 4. An "in-between" mode — project-defaulted sequence

Today: two modes only.
- **Bare** — `pytest` with no `--sequence`. `build_flat_plan_from_items`
  synthesizes a flat one-level tree from collected items.
- **Sequence** — `pytest --sequence=<name>`. `build_plan` walks the
  authored YAML.

The plan text described a *pretend* in-between via `addopts` pinning
`--sequence=<name>` in a starter's `pyproject.toml` — user types
`pytest`, pytest appends `--sequence=<name>` from `addopts`, it runs
as sequence mode. Not actually implemented anywhere in the repo today
(neither `pyproject.toml` nor `demo/pytest.ini` pins it).

A **real** in-between would be:

1. Add `default_sequence: str | None` to `ProjectConfig`
   (`litmus/models/project.py`).
2. In `pytest_configure`, if `--sequence` was not given, check the
   project config. If `default_sequence` is set, use it. Otherwise fall
   through to bare mode.
3. Three coexisting modes:
   - **Ad-hoc** — no project default, no CLI flag. Stock pytest.
     Exploratory.
   - **Project-defaulted** — project pins a default. `pytest` without
     flags = sequence mode.
   - **Explicit** — `--sequence=<name>` overrides.

Lightweight, explicit, no pytest.ini magic. Works well with the
"symmetric sequence calling" thread (#1) — a project-level default
sequence is the "root call-site" of the whole test suite.

Related: a fully principled version replaces bare mode with
"synthesize a sequence from directory structure" — each test dir
becomes a sub-sequence, files become groups, tests become leaves.
Bare-flat becomes bare-hierarchical. Bigger change; unifies the plan
model across all three modes (see A4 "file hierarchy as plan tree"
discussion for details).

### 5. Prereq as relationship; flow as policy (`skip_on` rename)

Today: `skip_on: [step_id]` is authored per-step, negatively framed,
and bakes the action ("skip") into the relationship. It exists only
because pytest's default is "run every test regardless of prior
failures" — Litmus inherited that posture without deciding it.

**Problems with the current frame:**
1. **Conflates relationship with action.** The natural hardware-test
   primitive is *prerequisite*; whether a failed prereq causes skip /
   abort / retry is a separate policy decision.
2. **Negatively framed.** "Skip if they failed" vs the positive
   "require they passed." Every other system in this space (OpenHTF,
   TestStand, `pytest-dependency`, GitHub Actions `needs:`) uses the
   positive frame.
3. **Doesn't compose.** Add "abort on fail," "retry on fail," and you
   get `skip_on`, `abort_on`, `retry_on` combinatorially. A single
   `requires:` + separate `on_prereq_fail:` policy composes cleanly.
4. **Fragile under flow changes.** If the sequence stops on fail by
   default, `skip_on` is redundant noise. If it continues, `skip_on`
   is load-bearing. Same YAML, opposite semantics.

**The cleaner frame — implicit chain as default:**

Every step's default prerequisite is its **previous sibling**. The
sequence's shape *is* the dependency graph. Authors don't repeat the
relationship on every step. The explicit field captures *exceptions*:

```yaml
- id: power_on
  test: test_power.py::test_dut_powers_on
- id: continuity
  test: test_cont.py::test_continuity
- id: rf_sweep
  test: test_rf.py::test_sweep
  # implicit: requires [continuity] (previous sibling)
- id: log_temperature
  test: test_env.py::test_temp
  independent: true        # opt out of the chain
- id: final_report
  test: test_report.py::test_summary
  requires: [calibration.cal_done]   # cross-sibling / cross-sequence
```

**Policy is separate and authored at the sequence level (overridable
per-step):**

```yaml
id: smoke
on_prereq_fail: skip | abort | retry   # default: skip
steps: [...]
```

**Open questions when we pick this thread up:**
- **Nesting.** For a sub-sequence call site, is the "previous sibling"
  the prior sibling at the parent level, or the last step inside the
  sub-sequence? Likely the parent-level sibling — sub-sequence is one
  atomic unit from the outside.
- **Vector iterations don't chain.** Iteration 2 of a vectorized step
  doesn't require iteration 1 to pass. Rule applies to *authored
  siblings*, not *expanded iterations*. Phase E's ADR sits inside
  this.
- **Cleanup / teardown.** Hardware test almost always has a
  "safe-state / power-down" step that runs regardless. `independent:
  true` covers it, but a first-class `teardown:` block (TestStand-style
  cleanup group) might be cleaner.
- **Parallel/independent sibling groups.** If two siblings are
  genuinely independent (not a chain), today's implicit-chain forces
  marking one `independent`. Alternative: an explicit `parallel:` or
  `group:` wrapper meaning "these children don't chain."

**Relation to A5.** A5 still stands — unresolved prereq refs should
raise, not warn. The rename doesn't change that; the new field name
just has the same authoring-time-error property. Subsumes the earlier
"skip_on naming" and "stop-on-fail default" threads into one design.

**Relation to A6 (vector-expansion fan-out).** Current semantics:
when a prereq is vector-expanded into N iterations, "any iteration
failed" triggers the skip. `requires:` should inherit that as the
default — it's the conservative hardware-test answer. If per-iteration
matching or "only skip if all failed" is ever needed, add an explicit
policy modifier; don't change the default.

### 6. Vector definition schema unification

**Today's state.** Two authored-config shapes for "vectors":

| Model | Shape | Used for |
|---|---|---|
| `TestConfig.vectors` | `VectorConfig \| list[dict] \| None` | Test-function config |
| `TestStepConfig.vectors` | `list[dict] \| dict \| None` | Sequence-step config |

Same concept, divergent unions. `_materialize_vectors` has a dead
`isinstance(raw, BaseModel)` branch to defensively handle `VectorConfig`
flowing into the step-config path — but Pydantic validation on
`TestStepConfig` wouldn't allow that to happen. A10 deletes the
branch.

**What unification looks like.**

```python
# Unified on TestStepConfig:
vectors: VectorConfig | list[dict] | dict | None = None
```

Then `_materialize_vectors` takes one clean union, `VectorConfig` is
the structured authoring form everywhere, loose dict/list stays as
an ergonomic shortcut for simple cases.

**Why not now.** Independent of this branch's scope. Re-introduces
the `BaseModel` branch with a real purpose. Worth doing as a small
targeted PR when someone next touches vector handling.

**Not in scope here.** `Vector(dict)` is fine as-is — it's a
runtime artifact, not config.

### 7. Phase E ADR — sequence outer vs test inner vector merge direction

**Context.** Phase E wires sequence-step `vectors:` into the test's
context inputs at runtime. When a sequence step declares `voltage=[12]`
and the test function it calls declares `voltage=[3.3, 5.0]`, which
wins?

**Three positions:**

- **(i) Sequence overrides test (caller semantics).** The caller is
  the sequence; caller values override callee defaults. Matches
  function-call intuition. Consistent with plan-walker Merge #1
  (`plan.py:293` — nearer-authored wins over inherited). Risk:
  sequence can silently push a test outside its validated range.
- **(ii) Test-function wins.** Test owns its valid input space;
  sequence can only layer orthogonal dimensions. Safe, restrictive —
  sequences can't repurpose a test.
- **(iii) Keys must be disjoint (error on collision).** Each layer
  must contribute a distinct dimension. Strictest. Matches
  "constraints are easy to remove" principle — start forbidding,
  lift if a real override pattern emerges.

**Suggested default.** (iii). Start strict. If authoring patterns
surface that demand override semantics, pick (i) or (ii) deliberately
at that point.

**Related decision.** If we later add (i), we also need to decide
whether a test declares *required* inputs (signature-style) that
sequences MUST supply — feeding into "sequences as typed callables"
from Future thread #1.

### 8. Sequence-driven collection

**Framing.** A `sequence.yaml` is a user-authored test plan — a
custom collection spec, not just a reordering hint over pytest's
default rglob. The sequence should be the authoritative source of
which tests run in sequence mode.

**Two sub-features, different sizes.**

**(a) Whitelist-deselect.** Already a B3 walk-back. Under
`--sequence=X`, anything pytest collected that isn't in the plan gets
deselected via `config.hook.pytest_deselected(items=unmatched)`.
Strict: CLI-named extras also deselected (add them to the sequence
or don't run).

**(b) Lift the `test_` naming requirement for sequence-referenced
functions.** Pytest's `python_functions = test_*` config filters
during collection, before the plugin sees items. A sequence can't
reference `measure_voltage` today — pytest never collects it. Two
paths forward:

- **Config-level.** Plugin sets `python_functions = *` so pytest
  collects every function. Sequence filters to the ones it wants.
  Simple, but bare mode also collects everything — noisy.
- **Plugin-level custom collection.** For sequence mode, the plugin
  drives collection using the sequence's node-id specs. Pytest's
  default rules don't apply in sequence mode. Cleaner separation but
  more code — we'd hook `pytest_collectstart` or similar and
  synthesize items ourselves.

**Implication of (b).** "test" stops being a pytest concept and
becomes a sequence concept — functions get promoted into the run by
the sequence, not by pytest's naming convention. Matches hardware
test mental model: the sequence author says "run these specific
functions," not "pytest discovers anything with `test_` prefix."

**Staging.** (a) is independent and small; do first. (b) is bigger
and needs a clear design for how bare mode and sequence mode differ
in collection rules — likely tied to the "installed means active"
principle (every bare-mode run is still a litmus run, so maybe bare
mode also drops the `test_` prefix? — needs explicit decision).

---

## Highest-impact to revisit (ordered)

1. **D2** — missing plan-tree walk means `not_run` rows are incomplete
2. **D1 + D5** — `status` column may be pure redundancy with `outcome`
3. **B1** — dead `_expand_sequence` delegator layer
4. **A10, C9, D3, D6** — "just in case" / partial hookups obscuring the
   real contract
5. **C1, C2** — bug fixes that should have been design discussions
