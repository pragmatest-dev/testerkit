# Config redesign — execution plan

Turns [`config-design.md`](config-design.md) (the decided design) into task
cards. Decision wording comes from [`sequences-and-yaml.md`](sequences-and-yaml.md)
(rows Y1–Y49). This file is the execution diary: the cards are the contract,
the progress log at the end records what happened.

**Status:** draft for owner approval. Nothing here is built.
**Written:** 2026-11-18, against branch `design/sequences-and-yaml-sweep` at `ed129166`.
All paths are relative to the worktree root.

---

## 1. One screen

| Phase | What | Cards | Blocked | Part-blocked | Tier | Depends on |
|---|---|---|---|---|---|---|
| 0 | Prototype gate (throwaway spike, design §10) | 5 | 0 | 0 | sonnet | — |
| 1 | Error type, sweep generators, limit bound checks | 8 | 0 | 0 | sonnet 6, haiku 2 | — |
| 2 | Spec shapes: ranges, dimension names, units, bands | 4 | 2 | 0 | sonnet (YAML edits haiku) | 1 |
| 3 | Sequences: model, loader, `--sequence`, steps, params, sweeps, roles | 10 | 2 | 2 | sonnet | 0 passed, 1 |
| 4 | Flow control and sub-sequences | 4 | 1 | 0 | sonnet | 3 |
| 5 | Profiles, test phase, phase policy | 5 | 0 | 2 | sonnet 4, haiku 1 | 3 (P5-3, P5-4: none) |
| 6 | Part identity, prompts, local files, fixture serial | 5 | 2 | 0 | sonnet | — |
| 7 | Stations, assets, instrument identity, calibration gate | 7 | 1 | 2 | sonnet | P5-4 for P7-6 |
| 8 | Switch protection | 5 | 0 | 1 (one test excluded) | sonnet | — |
| 9 | Run record columns | 2 | 1 | 0 | sonnet | 3, 5 |
| 10 | CLI, MCP, HTTP, operator UI | 4 | 0 | 0 | sonnet | 3, 5, 7 |
| 11 | User docs, examples, skills | 4 | 0 | 0 | sonnet (docs-writer), haiku | each phase |
| 12 | Retirements | 4 | 2 | 0 | sonnet 1, haiku 1 | all |
| | **Total** | **67** | **11** | **7** | | |

**Blocked** = the card cannot start until an owner answer (section 4).
**Part-blocked** = the card runs; one named part waits for an answer.
49 cards need no owner answer. Phases 1, 2, 6, 7, 8 and cards P5-3, P5-4 do
not depend on the prototype; phases 3, 4, 9, 10 and the rest of 5 do.

**Out of scope (do not build):**
- Design §8 — everything deferred to the test-code pass (Y49): typed connection
  values, `vectors.values()`, interface hints and the import-error rule, new
  marker helpers `testerkit_roles` / `characteristic()` / `connection()`, the
  six binding-mixture errors, `{connection: name}`, printing mode and retry
  grain in previews.
- Design §9 — every Open row (AD12, AD14, AD15, AD16, AD22, O3, T3, ST, O5–O8,
  O10–O16, O18, O19, N1, N2).
- Roadmap-deferred items: signal path and uncertainty, `always: true` cleanup
  step, all-of / absent keyed forms, where switching is declared.
- `tur_min` (O6), `default_part` (§6a says none), a `loop:` key (§3.5 says none).

**Blocked cards (11):** P2-3, P2-4, P3-1, P3-6, P4-3, P6-2, P6-4, P7-7, P9-2,
P12-1, P12-3.
**Part-blocked cards (7):** P3-2 (`{param:}` in generator arguments), P3-8
(sequence-level sweep names), P5-1 (profile `limits` grain), P5-3 (recording
the demotion reason), P7-5 (at-rest field name), P7-6 (instrument-reported
cal date), P8-5 (test 15). See section 4.

**Biggest consequence of the open rows:** sequences (phase 3) cannot ship
until O18 and O5 are answered, and bands (§5.2) cannot be built until O7
settles unit conversion.

**Three test-code-visible changes are in scope because the design settles them:**
the generator functions (`linear`, `logarithmic`, `repeat`; Y11), the
`testerkit_params` marker (Y13), and removal of `--part` (Y31). Nothing else
about test code changes (Y49).

---

## 2. Rules for every card

These apply to whoever executes a card (Sonnet or Haiku) and to the coordinator.

1. **Build only what the card says.** No extra fields, keys, flags, helpers or
   abstractions. If something needed is missing from the card, STOP and report;
   do not substitute.
2. **What the design does not mention stays exactly as it is today.** Example:
   the profile `runner:` block, `description` and `verify_requires_limit` are
   not mentioned in the design, so they are untouched.
3. **Names.** User-visible names (YAML keys, flags, env vars, columns, event
   fields, CLI commands, error text) come only from the design. Names for
   internal code (modules, classes, private helpers) are fixed in the cards.
   Where a card's error text is marked ‡ it was drafted here from the content
   the design requires and is not the owner's wording; the coordinator shows
   ‡ texts to the owner at the phase review.
4. **Pydantic everywhere.** New shapes are Pydantic models in
   `src/testerkit/models/`. Functions take and return models. `model_dump()`
   only when writing YAML or a JSON response.
5. **All YAML through `src/testerkit/store.py`.** No `yaml.safe_load` /
   `yaml.dump` anywhere else. New file kinds get `load_*` / `get_*` / `list_*`
   functions there, an entry in `FILE_LOADERS`, a branch in `detect_file_type`,
   and entries in `SCHEMA_MAP` and `GLOB_MAP` in `src/testerkit/schema_export.py`.
6. **Top-level imports.** In-function imports only to break a real cycle or to
   defer numpy-class dependencies.
7. **No backward compatibility.** No aliases, no deprecation paths, no dual
   handling. A removed name errors with the replacement where the design says
   so; otherwise it is simply gone. No comments or doc text narrating a removal.
8. **Tests.** Tests write to the project data dir (`resolve_data_dir()`), never
   a `tmp_path` daemon. Isolation is by identifier: a `uuid4` `run_id` /
   `session_id` and a unique `--uut-serial` per test. Pytester tests follow
   `tests/test_execution/test_markers_sidecar.py` (`pytest_plugins = ["pytester"]`,
   `pytester.makepyfile`, `pytester.runpytest`) and never pass `--data-dir`.
   `tests/test_conventions.py` must stay green. No flaky markers.
9. **Commands.** Every command runs under `timeout 300`. One command, one
   purpose. The full suite runs once, as the last gate of a phase, in chunks
   that each fit the limit. Before a card is reported done:
   `timeout 300 uv run ruff check .`, `timeout 300 uv run ruff format --check .`,
   `timeout 300 uv run pyright src/testerkit/<touched package>`.
10. **Generated reference docs.** Never hand-edit between `<!-- GENERATED:… -->`
    markers. After any change to a model in `src/testerkit/models/`, an event in
    `src/testerkit/data/events.py`, a CLI command, a pytest option or an HTTP
    route, run `timeout 300 uv run python scripts/generate_reference_docs.py --all`
    and include the diff.
11. **User docs.** Each card lists the pages it makes wrong. Page edits follow
    the per-page rule: fix one page, audit it (`audit-accuracy` agent), reach
    zero critical findings, then the next page. No file:line citations, private
    names or internal class names in pages outside `docs/_internal/`.
12. **Commits.** Foreground only, hooks on, never `--no-verify`. One card, one
    commit, unless the card says otherwise.
13. **Concurrent agents** each work in their own git worktree.

---

## 3. What exists today (checked in source on 2026-11-18)

Cards reuse these. If a card finds any row untrue, that is a STOP.

| Thing | Where | Fact |
|---|---|---|
| Inline generators | `src/testerkit/expand.py` | `linspace`, `arange`, `logspace`, `geomspace`, `repeat(value, n)`; numpy floats |
| YAML generators | `src/testerkit/store.py` `_RANGE_EXPANDERS`, `expand_ranges`, called by `_read_yaml` | Positional lists: `{linspace: [a, b, n]}`, also `range` |
| Range strings | `src/testerkit/utils/ranges.py` `expand_numeric_range`, `generate_numeric_range`; used by `src/testerkit/execution/vectors.py` `_expand_values` | `"start:stop:step"` for sweep values |
| Channel/pin range strings | `src/testerkit/utils/ranges.py` `expand_range`; used by `InstrumentCapability.resolved_channels`, `PartCharacteristic.resolved_pins`, `ui/pages/designer/matching.py` | `"1:4"`, `"CH[1:4]"` — a different feature; not touched by this plan |
| Marker-field models | `src/testerkit/models/test_config.py` | `SweepEntry`, `MockEntry`, `RetryConfig`, `PromptConfig`, `MeasurementLimitConfig`, `Limit`, `TestEntry`, `SidecarConfig` |
| Same-layer length check | `SweepEntry._validate_zip_dim_coherent` | Already errors; message prints a dict of lengths |
| Limit check | `Limit.__contains__`, `_COMPARATOR_CHECKS` | One-sided codes ignore the other bound; a missing own bound passes every value |
| Limit resolution | `src/testerkit/execution/sidecar.py` `resolve_limit`, `_resolve_single` | Bands: first match wins. `expr`, `lookup`, `steps` not resolved. Reads `profile.guardband_pct`, a field `ProfileConfig` does not have (always 0) |
| Spec bands | `src/testerkit/models/capability.py` `RangeSpec` (`min`/`max`/`unit`), `PointSpec`, `ListSpec`, `SpecBand`, `band_matches`, `ConditionKey`, `Capability._validate_band_when_keys` | Inclusive both ends; first match in `PartCharacteristic.get_spec_at` |
| Sidecar | `src/testerkit/execution/sidecar.py` `load_sidecar` (reads YAML directly), `merged_test_entry`; `src/testerkit/execution/cascade.py` `cascade_for` | Sidecar then profile, last wins |
| Markers from config | `src/testerkit/pytest_plugin/markers.py` `apply_entry_markers(item, entry)` | Turns a `TestEntry` into `testerkit_*` markers on an item |
| Sweep → parametrize | `src/testerkit/pytest_plugin/sweeps.py`; `hooks.py` `pytest_generate_tests` | A test taking `vectors` gets the matrix and runs once; otherwise one item per vector |
| Class sweep order | `hooks.py` `_reorder_class_sweep_items`, `_ensure_class_container` | Class-level sweep runs the class once per outer value |
| Step identity | `hooks.py` `_build_collected_items` | `step_path` = `Class/function` from `func.__name__`; two instances of one test collide |
| Step inputs | `hooks.py` `_step_vector_for_item` | `callspec.params` become the step's `inputs` |
| Profiles | `src/testerkit/models/project.py` `ProfileConfig(TestEntry)`; `src/testerkit/execution/profiles.py` | `facets`, `extends`, `station_type`, `fixture`, `verify_requires_limit`; `load_project` merges `profiles/*.yaml` into `ProjectConfig.profiles` |
| Phase | `execution/profiles.py` `resolve_test_phase` | Demotes to `development` on mocks or dirty git; no reason recorded |
| Options | `hooks.py` `pytest_addoption` | `--uut-serial` (default `UUT001`), `--uut-part-number`, `--uut-revision`, `--part`, `--guardband`, `--fixture`, `--station`, `--test-phase`, `--test-profile`, `--no-test-profile`, auto facet flags, `required_inputs` flags |
| Part selection | `pytest_plugin/__init__.py` `part` fixture, `_autodiscover_part` | `--part` first, then part number; broken part files are skipped |
| Serial prompt | `pytest_plugin/helpers.py` `prompt_for_serial` | Bare `input()` |
| Prompt path | `src/testerkit/prompts/core.py` `ask`, `set_prompt_handler`, `_auto_confirm` | UI bridge registered in `pytest_sessionstart` when `TESTERKIT_API_URL` is set |
| Required inputs | `execution/profiles.py` `resolve_required_inputs` | Runs in `pytest_configure`, before the UI bridge is registered |
| Step alias map | `src/testerkit/execution/accessors.py` `InstrumentAccessor.__call__`; `execution/_state.py` `get/set_current_step_aliases` | Read on every `instrument("…")` call; `pytest_runtest_setup` clears it; nothing fills it |
| Role fixtures | `hooks.py` `pytest_configure` (`_InstrumentFixtures`) | Session-scoped, one per station role, returns `instruments.get(role)` |
| Station model | `src/testerkit/models/station.py` | `StationInstrumentConfig` (`type`, `driver`, `resource`, `catalog_ref`, `mock`, `channels`, `description`, `mock_config`); `StationType`, `validate_station_against_type` |
| Asset model | `src/testerkit/models/instrument_asset.py` `InstrumentAssetFile` | `id`, `protocol`, `driver`, `resource`, `catalog_ref`, `info`, `calibration` |
| Role-name join | `src/testerkit/instruments/loader.py` `resolve_station_instruments` | `instrument_files.get(role)`; sets `instrument_id=role` |
| Driver resolution | `src/testerkit/instruments/pool.py` `_resolve_driver_class` | Role `driver` → catalog entry `driver` |
| Identity check | `src/testerkit/instruments/lifecycle.py` `verify_and_wrap` → `verify_instrument_identity(..., strict=False)` | Warns only |
| Calibration | `lifecycle.py` `check_calibration` | Warns only |
| Instrument events | `src/testerkit/data/events.py` `InstrumentConnected`, `IdentityVerified` (defined, never emitted), `CalibrationWarning` | `InstrumentConnected` is emitted twice per role: `execution/instrument_events.py` at run start and `pool.py` `_emit_connected` at connect |
| Instrument entry at rest | `src/testerkit/data/schemas.py` `_INSTRUMENT_STRUCT`; `data/backends/_row_helpers.py` `INSTRUMENT_STRUCT_FIELDS` | Fields `name`, `id`, `driver`, `resource`, `protocol`, `manufacturer`, `model`, `serial_number`, `firmware`, `cal_*`, `mocked`. The struct field is `id`, not `instrument_id` |
| Run start | `events.py` `RunStarted`; built in `pytest_plugin/__init__.py` `_emit_run_start_events` from `run_scope.test_run`; projected by `_row_helpers.run_context_from_run_started` | Has `fixture_id`, `test_phase`; no sequence, profile or fixture serial |
| Additive columns | `src/testerkit/data/schema_versions.py` docstring | A nullable column may be added inside an epoch without a version bump |
| Locks | `src/testerkit/instruments/locks.py` `acquire_resource`, `release_resource`, `lock_holder`, `ResourceMeta`, `ResourceInUse` | One exclusive OS file lock per key string; frees on process death; holder details stay in the file |
| Step reservations | `pool.py` `InstrumentPool.reserve`, `release_reservation` | Keyed by resource address |
| Routes | `src/testerkit/instruments/route_manager.py` `RouteManager` | Switch lock keyed by role name (`_acquire_lock_if_needed`); channel ownership in memory (`_channel_owners`); nothing in `src/` calls `open_all` |
| Global config | `src/testerkit/models/global_config.py` `GlobalConfig` (`url`); `store.load_global_config` / `save_global_config`; `data/data_dir.py` `_global_home` | Home is `TESTERKIT_HOME` or the platform data dir, not `~/.testerkit` |
| Validation | `src/testerkit/validation.py` `validate_yaml`; `src/testerkit/cli/validate.py` | Returns `list[str]` |
| CLI | `src/testerkit/cli/__init__.py` imports each command module | No `sequences` or `profiles` commands; no `match` command |
| MCP | `src/testerkit/mcp/tools.py` `_list_entities`, `_get_entity`, `match_tool`; `mcp/server.py` | `testerkit_project(action=list/get)` covers stations, parts, fixtures, catalog, assets |
| HTTP | `src/testerkit/api/app.py` | `/stations`, `/parts`, `/match`, …; no `/sequences` or `/profiles` |
| UI runner | `src/testerkit/api/runner.py` `_run_tests`; `api/models.py` `LaunchRequest` | Passes `--part={req.part_id}` |
| Reference branch | `feat/sequence-hierarchy` | Predates the rename: its code is under `litmus/` (`litmus/execution/plan.py`, `plugin.py`). Read for ideas only; nothing merges |
| Catalog files in this worktree | `src/testerkit/catalog/generic/` (6), `examples/06-station-catalog/catalog/` (2), `examples/07-profiles/catalog/` (2) | No root `catalog/` folder here |

**Mismatches between the design and the code** (each is raised in a gate or a card):

1. The design says each run instrument entry has `instrument_id`. At rest the
   struct field is `id`; `instrument_id` is the event field. See gate G-ID.
2. The design says "the Latest key includes `sequence_id`". No Latest key
   exists in this repo. The nearest thing is the first/last-run partition
   `(uut_serial_number, part, station, phase)` in
   `src/testerkit/analysis/measurements_query.py`. See gate G-LATEST.
3. Switch test 15 in the research list depends on `switching: step`, which
   Y49 moved to the test-code pass. See P8-5.
4. The design's station example merges a bench role into its design role
   (`dmm: {resource: …}` over `dmm: {type, instrument_id}`). Today's `base:`
   merge replaces a whole section. Role-level merge is open row O3. See P7-6.
5. `linspace`-family removal says "retire after usage trace" for
   `utils/ranges.py`. The trace (above) shows `expand_range` serves channel and
   pin lists, which the design does not discuss. This plan leaves it alone.

---

## 4. Owner gates

A blocked card does not start until its gate has a written answer in the
decision log. The coordinator asks; agents never pick.

| Gate | Question (design reference) | Blocks |
|---|---|---|
| G-O18 | Key name for the step list (O18). The design's examples use `steps:`. | P3-1 uses the answer; everything in phases 3–5 that reads the key |
| G-O5 | Step identity in data: a new `step_id` column or reuse `step_path` (O5, §7). | P3-6 |
| G-O7 | Deferral of: `{param:}` inside generator arguments, YAML steps calling classes, synonym autofix / CI mode, pint, net driver check (O7). | P2-3 (pint or prefix table); the `{param:}`-in-generator item in P3-2 |
| G-O14 | Is an unknown unit an error (O14)? | P2-3 |
| G-O8 | Home of `gate:` — own key or a `prompts` entry (O8). | P4-3 |
| G-O10 | Override grain for a profile changing a step's `limits` (O10, O12). | The `limits` part of P5-1 |
| G-T3 | May a profile set a sequence's top-level params (T3)? | No card; P5-1 rejects it until answered |
| G-REASON | Field name for the recorded demotion reason (§4, §7 say it is recorded; no name given). | The record part of P5-3 |
| G-LOCAL | Key names in `~/.testerkit/config.yaml` for "which bench this PC is" and "fallback data dir", and the shape of per-role addresses in `.testerkit/local.yaml` (§6 names only `data_dir` and `recent:`). Also whether the global home moves to `~/.testerkit` (today `TESTERKIT_HOME` or the platform dir). | P6-2, P6-4 |
| G-A4 | Was A4 adopted whole: does `mock_instruments` leave `testerkit.yaml` (§6)? | P12-3 |
| G-O3 | `base:` merge grain for stations, per role or whole section (O3). | P7-6 |
| G-ST | How a profile names a station design (ST). | P7-6 |
| G-ID | At-rest instrument struct field `id`: keep the name and store the catalog id in it, or rename to `instrument_id` (not additive). | The at-rest part of P7-4 |
| G-LATEST | Which query is "Latest", so `sequence_id` can join its key (§3.8, §7). | P9-2 |
| G-SWEEPKEY | Must a sequence-level sweep name also be declared in the sequence's top-level `params:`? (§3.4–3.5 do not say.) | The sequence-level half of P3-8 |
| G-CALREAD | How is a calibration date read from an instrument (§6e "an instrument-reported cal date")? No reader exists. | That one condition in P7-6 |
| G-O11 | What `testerkit init` writes once sidecars are gone (O11). | P12-1 |
| G-O15 | The `steps` limit form still uses `below:` (O15). The design also gives no evaluation rule for `expr`. | §5.5 wiring — no card exists; see section 19 |
| G-E4 | Migration of config outside this repo (O5 E4). | Nothing in this plan; in-repo files are edited by hand in each card |

---

## 5. Phase 0 — Prototype gate (design §10, Y14)

A throwaway spike. It proves three things before anything is built on §3. It
never merges.

**Where:** a new worktree and branch `spike/sequence-prototype` cut from
`design/sequences-and-yaml-sweep`. The spike may edit anything in `src/` on
that branch. Spike test files live in `tests/test_spike_sequence/`.
**Hard rule for the spike:** no private pytest API. No attribute starting with
`_` on any pytest object, no `import _pytest`. `timeout 300 grep -rnE "\._[a-z]|import _pytest|from _pytest" <new spike files>` must return nothing for pytest objects.
**Reference only:** `git show feat/sequence-hierarchy:litmus/execution/plan.py`
and `…:litmus/execution/plugin.py`. That branch used a synthetic call-site
parametrize; read it, copy nothing wholesale.

### P0-1 · Collect a two-step sequence file — sonnet
- **Goal:** a YAML file yields pytest items (§3.1).
- **Do:** in the spike branch add a `pytest_collect_file` hook in
  `src/testerkit/pytest_plugin/hooks.py` that returns a `pytest.File` subclass
  for `sequences/*.yaml` when `--sequence <id>` is given. Its `collect()` reads
  the file through a spike-only `store.load_sequence` and yields one
  `pytest.Function.from_parent(parent, name=<step id>, callobj=<callable>)` per
  step. Resolve `test: tests/test_rail.py::test_rail` by importing the module
  from the path with `importlib` and taking the attribute. (Route A.)
- **If Route A cannot get fixtures injected** into those items using public
  API only, switch to Route B: pass the referenced node ids to pytest as
  ordinary arguments and distinguish instances with
  `metafunc.parametrize("_testerkit_step", [...], ids=[<step ids>], indirect=True)`
  in `pytest_generate_tests`. Record which route was used.
- **Fixture file:** `tests/test_spike_sequence/` with a pytester test that
  writes `tests/test_rail.py` (one test `test_rail(context, verify)` calling
  `verify("v_rail", 3.3, limit={"low": 3.2, "high": 3.4, "unit": "V"})`) and
  `sequences/buck.yaml` with two steps `rail_a` and `rail_b`, both
  `test: tests/test_rail.py::test_rail`.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q`
- **Done when:** `pytester.runpytest("--sequence", "buck", "-v")` reports 2 passed and the two item names contain `rail_a` and `rail_b`.
- **STOP if:** neither route yields two fixture-injected items with public API.

### P0-2 · Criterion 1: two instances record as two steps — sonnet
- **Goal:** §10 item 1.
- **Do:** in the spike branch make `_build_collected_items` and the step naming
  in `pytest_runtest_call` use the step id for `step_path` when the item came
  from a sequence.
- **Pass:** for a run with a unique `--uut-serial` (uuid4 hex), reading the run
  back through `StepsQuery` (`src/testerkit/analysis/steps_query.py`) gives
  exactly two step rows, `step_path` values `rail_a` and `rail_b`, both
  `step_retry == 0`, distinct `step_index`, each with one measurement `v_rail`.
- **Fail:** one row, or the second instance appears as `step_retry == 1`, or a vector of the first.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q -k two_steps`

### P0-3 · Criterion 2: `params` overrides a defaulted argument — sonnet
- **Goal:** §10 item 2; the open item in §3.4.
- **Do:** test function `def test_rail(context, verify, vin=5.0)` records
  `context.observe("vin", vin)`. Step `rail_a` has no params; step `rail_b` has
  `params: {vin: 3.3}`. Deliver the value by wrapping: the item's `callobj` is a
  new function whose signature omits `vin` and which calls the original with
  `vin=3.3` (build the signature with `inspect.signature(...).replace(...)` and
  set `__signature__`). Do not call `metafunc.parametrize` for `vin`.
- **Also prove the marker form** (needed by P3-7): a plain collected test
  (no sequence) decorated `@pytest.mark.testerkit_params(vin=3.3)` receives
  3.3, using the same wrapping through the public `pytest_pycollect_makeitem`
  hook.
- **Pass:** step `rail_a` observes 5.0, step `rail_b` observes 3.3; the
  marker test observes 3.3; other fixtures still inject; the private-API grep
  is clean.
- **Fail:** any private attribute needed, or pytest raises on the defaulted argument.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q -k params_default`

### P0-4 · Criterion 3: a step runs a test from an installed package — sonnet
- **Goal:** §10 item 3; the `package.module::name` form in §3.2.
- **Do:** in the pytester directory create a package `spikelib/` with
  `spikelib/checks.py::test_rail`, make it importable (`pytester.syspathinsert()`),
  and reference it as `test: spikelib.checks::test_rail`. Resolve with
  `importlib.import_module`. A reference containing `/` or ending `.py` before
  `::` is a path; otherwise it is a module.
- **Pass:** the step runs, records one step row, and fixtures from the
  project's `conftest.py` inject.
- **Fail:** fixtures do not inject for a test defined outside the rootdir.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q -k installed_package`

### P0-5 · Report — sonnet
- **Do:** append to this file's progress log: route used (A or B); for each
  criterion pass or fail with the test name; the exact public pytest API relied
  on; anything in `hooks.py` that had to change and why; whether class
  containers, retry (`testerkit_retry` → `flaky`) and the `vectors` fixture
  still work on sequence items (run
  `timeout 300 uv run pytest tests/test_execution/test_class_step_containers.py tests/test_execution/test_vectors_fixture.py -q`).
- **Gate result:** all three pass → phase 3 may start, and its cards use the
  proven route. Any fail → **stop everything in phases 3–5 and report to the
  owner** (Y14: "re-plan before building on A1"). Phases 1, 2, 6, 7, 8 and
  cards P5-3, P5-4 do not depend on the gate.
- The spike branch stays unmerged as reference. Delete its worktree after the report.

---

## 6. Phase 1 — Error type, generators, limit bounds

No dependency on the prototype. Each card ships alone.

### P1-1 · One error type for config mistakes — sonnet
- **Goal:** P1 ("file, field and the fix").
- **Create:** `src/testerkit/config_errors.py` with
  `class ConfigError(ValueError)` taking keyword arguments `file: Path | None`,
  `field: str | None`, `problem: str`, `fix: str | None`, and
  `class ConfigWarning(UserWarning)`. `str(ConfigError)` renders
  `"<file>: <field>: <problem>\n  Fix: <fix>"`, omitting absent parts.
- **Change:** `src/testerkit/validation.py` `_run_loader` — no code change
  needed (it already catches `ValueError`); add a test proving a `ConfigError`
  comes back as one string.
- **Reuse:** `validation._format_validation_error` stays for Pydantic errors.
- **Tests:** `tests/test_config/test_config_errors.py` — rendering with all
  parts, with no fix, with no file; `validate_yaml` returns the rendered text.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_config_errors.py -q`
- **Docs:** none.
- **Done when:** tests pass; no other module changed.
- **STOP if:** you want to change `validate_yaml`'s return type. It stays `list[str]`.

### P1-2 · Python generators `linear`, `logarithmic`, `repeat` — sonnet
- **Goal:** §3.5, Y11.
- **Change:** `src/testerkit/expand.py` — replace the five functions with:
  - `linear(start, stop, *, step=None, count=None) -> list`
  - `logarithmic(start, stop, *, count) -> list`
  - `repeat(value, count) -> list`
  Update `src/testerkit/__init__.py` exports. Delete `linspace`, `arange`,
  `logspace`, `geomspace` from both.
- **Behaviour (all from §3.5):**
  - `linear`: keyword-only `step`/`count`; exactly one of them; both ends
    included; `count` ≥ 2 is the total; `step` is a positive size and direction
    comes from start/stop; a step that does not land on stop is an error.
  - `logarithmic`: real values, both > 0, both ends included, `count` ≥ 2.
  - `repeat(value, count)`: `count` copies.
  - Arithmetic uses `decimal.Decimal` built from `str()` of each typed
    argument; results are returned as `float` (or `int` when every value is
    integral and the inputs were ints).
- **Errors (‡), each a `ConfigError` with `field` = the generator name:**
  - both or neither of step/count: `linear needs exactly one of step or count.`
  - `linear(0, 1, step=0.3)`: `linear step 0.3 does not land on stop 1 (last value 0.9).` Fix: `use step=0.25, or count=<n>, or change stop to 0.9.`
  - `step <= 0`: `linear step must be a positive size; direction comes from start and stop.`
  - `count < 2`: `count must be at least 2 (it is the total number of values, both ends included).`
  - `logarithmic` with a value ≤ 0: `logarithmic start and stop must both be greater than 0 (real values, not exponents).`
- **Tests:** rewrite `tests/test_config/test_expand_helpers.py`: `linear(0, 1, count=3) == [0, 0.5, 1]`; `linear(0, 1, step=0.1)` has 11 values and the last is exactly `1.0`; descending `linear(5, 1, step=1)`; each error above; `logarithmic(10, 1e6, count=6) == [10, 100, 1e3, 1e4, 1e5, 1e6]`; `repeat("a", 3)`; positional `linear(0, 1, 3)` raises `TypeError`.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_expand_helpers.py -q`
- **Docs:** P1-8.
- **Done when:** `timeout 300 grep -rn "linspace\|arange\|logspace\|geomspace" src/testerkit/expand.py src/testerkit/__init__.py` returns nothing.
- **STOP if:** any caller in `src/` imports the removed names other than `store.py` (handled in P1-3). `data/exporters/mdf4.py` and `data/channels/window.py` use numpy's own functions; leave them.

### P1-3 · YAML generators with named arguments; old names error — sonnet
- **Goal:** §3.5, Y11, P5 (same names in Python and YAML), P7 (keys only).
- **Change:** `src/testerkit/store.py` — replace `_RANGE_EXPANDERS` and
  `expand_ranges` so that a single-key mapping whose key is `linear`,
  `logarithmic` or `repeat` and whose value is a **mapping** is expanded by
  calling the P1-2 function with those keys as keyword arguments
  (`{linear: {start: 0, stop: 1, count: 3}}`, `{repeat: {value: 5, count: 3}}`).
  Keep the function name `expand_ranges` and its call in `_read_yaml`.
- **Errors (‡):**
  - old name (`linspace`, `arange`, `logspace`, `geomspace`, `range`) as a
    single key with a list value: `'<old>' was removed.` Fix:
    `use {linear: {start, stop, count}}` (for `linspace`),
    `{linear: {start, stop, step}}` (`arange`, `range`),
    `{logarithmic: {start, stop, count}}` (`logspace`, `geomspace`).
  - new name with a list value: `'linear' takes named arguments, not a list.` Fix: `write {linear: {start: …, stop: …, count: …}}.`
  - unknown argument name: list the accepted names.
  - Add the file path: `_read_yaml(path)` catches `ConfigError` with `file=None` and re-raises with `file=path`.
- **Reuse:** the tree walk in today's `expand_ranges`.
- **Tests:** rewrite `tests/test_config/test_expander_wiring.py`; update the
  generator cases in `tests/test_config/test_markers.py` and
  `tests/test_execution/test_markers_sidecar.py` to the new names.
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_execution/test_markers_sidecar.py -q`
- **Docs:** P1-8.
- **Done when:** a YAML file with `{linspace: [0, 1, 3]}` fails `testerkit validate` with the replacement text.
- **STOP if:** `tests/test_server_contract.py` fails — it mentions these names; report what it asserts before changing it.

### P1-4 · Remove `"start:stop:step"` strings for sweep values — sonnet
- **Goal:** §3.5, Y11.
- **Change:** `src/testerkit/execution/vectors.py` `_expand_values` — a string
  value is no longer expanded; a string containing two `:` separators that
  parses as numbers raises `ConfigError` (‡): `range strings were removed.`
  Fix: `use linear(start, stop, step=…) or a list.` Delete
  `expand_numeric_range`, `generate_numeric_range` and `_generate_float_range`
  from `src/testerkit/utils/ranges.py` and the `expand_numeric_range` export
  from `src/testerkit/utils/__init__.py`.
- **Leave alone:** `expand_range` and `_expand_int_range` (channel and pin lists).
- **Tests:** update `tests/test_execution/test_vectors.py` and `tests/test_utils/`
  cases that use numeric range strings; add the error case.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_vectors.py tests/test_utils -q`
- **Done when:** `timeout 300 grep -rn "expand_numeric_range\|generate_numeric_range" src tests` returns nothing.
- **STOP if:** any caller other than `execution/vectors.py` uses the deleted functions.

### P1-5 · Same-layer mismatch names both lengths — haiku
- **Goal:** §3.5, Y6.
- **Change:** `src/testerkit/models/test_config.py`
  `SweepEntry._validate_zip_dim_coherent` — replace the message with (‡):
  `keys in one sweep layer step together and must have equal lengths: <a> has <n>, <b> has <m>. Put them in separate layers to multiply them.`
  Name the first two keys whose lengths differ.
- **Tests:** `tests/test_config/test_models.py` — one case asserting both names and both lengths appear.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_models.py -q`
- **STOP if:** the validator is not as described in section 3.

### P1-6 · Bound shape checks on limits — sonnet
- **Goal:** §5.1, Y22, Y24.
- **Change:** `src/testerkit/models/test_config.py`:
  - add one module-level function `check_bound_sides(low, high, comparator)`
    and call it from a `model_validator(mode="after")` on `Limit` and on
    `MeasurementLimitConfig` (only when its `comparator` is set).
  - add a `model_validator(mode="before")` on both that rejects the keys
    `min`, `max`, `above`, `below`.
- **Behaviour:** `LT`/`LE` take only `high`; `GT`/`GE` take only `low`; the
  wrong side present, or the own side missing, is an error.
  `GELE`/`GELT`/`GTLE`/`GTLT` are unchanged. `EQ`/`NE` are unchanged.
- **Errors (‡):**
  - `{low: 5, comparator: LT}`: `comparator LT uses only 'high'; 'low' is not allowed.` Fix: `write {high: 5, comparator: LT}, or use GT/GE for a lower bound.`
  - `min` / `max`: `'min' is not a limit key. Did you mean 'low'?` / `… 'max' … 'high'?`
  - `above` / `below`: `'above' is not a limit key. Did you mean {low: <value>, comparator: GT}?` / `'below' … {high: <value>, comparator: LT}?`
- **Leave alone:** `LimitStepConfig` (its `below:` is open row O15).
- **Tests:** `tests/test_config/test_models.py` — each error; the case from
  Y24 (`{low: 5, comparator: LT}` must now fail to load); valid one-sided and two-sided limits still load; `Limit.from_row` with a one-sided comparator and only its own bound still works.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_models.py tests/test_execution/test_limits.py tests/test_execution/test_when_limits.py -q`
- **Docs:** `docs/how-to/execution/limits.md` (one-sided limits), via P11.
- **STOP if:** existing stored rows are rebuilt through `Limit.from_row` with a wrong-side bound in any test fixture — report the fixture; do not loosen the check.

### P1-7 · Role wording in tool output — sonnet
- **Goal:** §5.1 ("Tool output words each role").
- **Change:** add `describe_bound(low, high, comparator, unit, role)` in
  `src/testerkit/models/test_config.py`, `role` one of `"limit"`, `"when"`,
  `"range"`. Output forms, copied from the design:
  `limit 3.20 ≤ x ≤ 3.45 V`, `applies when …`, `range 1 mV to 750 V`.
  One-sided: `limit x < 5 V`. Use `≤` for inclusive and `<` for exclusive edges.
  Use it in one place: the failure text built in
  `src/testerkit/execution/verify.py` (the exception that today renders
  `fails {self.limit!r}`). `Limit.__repr__` itself is unchanged.
- **Tests:** `tests/test_config/test_models.py` — the three design examples verbatim, plus each comparator.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_models.py tests/test_execution/test_verify_cascade.py -q`
- **STOP if:** that failure text is not built in `verify.py`; then add the function and its tests only, and report.

### P1-8 · Docs and examples for phase 1 — sonnet (docs-writer), then haiku
- **Pages (one at a time, audit each):** `docs/how-to/execution/vector-expansion.md`
  (new generator names and named arguments; say "vectors", never "points";
  define `sweeps` = the loop definition and vectors = the expanded rows, Y3),
  `docs/reference/pytest/markers.md` (the unequal-length example is an error,
  Y6), `docs/tutorial/03-fixtures.md`, `docs/tutorial/05-configuration.md`,
  `docs/how-to/execution/writing-tests.md`.
- **Example:** `examples/03-inline-limits/tests/test_rail.py` — new generator names.
- **Generated (haiku):** `timeout 300 uv run python scripts/generate_reference_docs.py --all`; this also fixes the "cross-products" comment in `docs/reference/configuration.md` only if it sits inside generated markers — if it is hand-written text, the docs-writer fixes it (Y6).
- **Run:** `timeout 300 uv run pytest examples/03-inline-limits -q` and `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** `timeout 300 grep -rn "linspace\|arange\|logspace\|geomspace" docs examples src/testerkit/skills --include=*.md --include=*.py --include=*.yaml` shows only `docs/_internal/`.

---

## 7. Phase 2 — Spec shapes

### P2-1 · `RangeSpec` uses `low` / `high` / `comparator` — sonnet, YAML edits haiku
- **Goal:** §5.1, Y22, Y24 ("`RangeSpec` `min`/`max` → `low`/`high` + comparator").
- **Change:** `src/testerkit/models/capability.py` `RangeSpec` — fields `low`,
  `high`, `comparator: Comparator = Comparator.GELE`, `unit`; same `before`
  validator as P1-6 for `min`/`max`/`above`/`below`; same `check_bound_sides`.
  `band_matches` honours the comparator edges (reuse `_COMPARATOR_CHECKS`'
  logic through one shared function; do not write a second table).
  Update every reader of `.min` / `.max` on a `RangeSpec`: find them with
  `timeout 300 grep -rnE "\.range\.(min|max)|RangeSpec\(|spec\.(min|max)|range_max" src/testerkit`
  (expected in `matching/service.py`, `models/capability.py`, `models/part.py`,
  `execution/limits.py`, `parts/context.py`, `reports/datasheet.py`,
  `ui/pages/designer/`, `ui/pages/parts/`, `mcp/tools.py`).
- **YAML (haiku, by hand, no script):** the 6 files in
  `src/testerkit/catalog/generic/`, the catalog and parts files under
  `examples/`, and YAML embedded in `src/testerkit/init.py` and
  `src/testerkit/mcp/tools.py` templates: `min:` → `low:`, `max:` → `high:`
  inside `range:` and `when:` mappings only.
- **Tests:** update `tests/test_config/test_models.py`, `tests/test_matching/`,
  `tests/test_catalog/`, `tests/test_parts/`; add: half-open band
  `{low: 1, high: 2, comparator: GELT}` does not match 2; `{min: 1}` gives the
  did-you-mean error.
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_matching tests/test_catalog tests/test_parts -q`
- **Docs:** `docs/reference/catalog/schema.md`, `docs/concepts/configuration/capabilities.md`, `docs/concepts/configuration/parts.md`, `docs/tutorial/06-specifications.md`, `docs/tutorial/08-capabilities.md`; the `testerkit-datasheets` and `testerkit-parts` skills (`src/testerkit/skills/`); regenerate reference docs.
- **Done when:** `timeout 300 grep -rnE "\{min:|^\s+min:|^\s+max:" src/testerkit examples --include=*.yaml` returns nothing.
- **STOP if:** a catalog outside this worktree must be migrated (gate G-E4), or `Attribute` / `Control` use `min`/`max` under a different model than `RangeSpec` — report which.

### P2-2 · Dimension names: one data file, project additions, near-name warning — sonnet
- **Goal:** §5.3, Y24, Y25.
- **Create:** `src/testerkit/models/dimensions.yaml` — one row per shipped
  name: `name`, `quantity`, `unit` or `values`, optional `synonyms`
  (each `{name, remove_after: <date>}`). Seed it from the 27 members of
  `ConditionKey` and their notes in `CONDITION_KEY_META`
  (`src/testerkit/utils/enum_meta.py`). Model `DimensionEntry` /
  `DimensionList` in `src/testerkit/models/dimensions.py`; loader
  `load_dimensions()` in `store.py`.
- **Change:**
  - `ConditionKey` in `capability.py` is generated from the file: add a
    `dimensions` section to `scripts/generate_reference_docs.py` that writes the
    enum members between generated markers in `capability.py` and the docs
    table in `docs/reference/catalog/schema.md`; a test asserts the enum equals
    the file.
  - `ProjectConfig` (`models/project.py`) gains `dimensions: list[DimensionEntry]`.
    A project entry whose `name` or synonym equals a shipped name or synonym is
    an error; one synonym mapped to two names is an error.
  - `Capability._validate_band_when_keys`: a `when:` name within edit distance
    2 of a shipped name (and not itself known) warns with `ConfigWarning` (‡):
    `'freq' is close to the standard name 'frequency'. Did you mean 'frequency'?`
  - A synonym in a file loads, warns (‡ `'<syn>' is a synonym for '<name>' and will be removed after <date>; use '<name>'.`), and the loaded model holds the standard name.
- **Not in this card:** autofix and CI-error mode (G-O7); catalog-wide name reconciliation outside this worktree.
- **Tests:** `tests/test_config/test_dimensions.py` — enum equals file; project adds a name; redefinition error; double-mapped synonym error; near-name warning; synonym stored as the standard name.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_dimensions.py tests/test_catalog -q`
- **Docs:** `docs/reference/catalog/schema.md` (generated table), `docs/reference/configuration.md` (generated).
- **STOP if:** the generator cannot write into a `.py` file with the existing marker mechanism without a new mechanism — report; do not hand-maintain two lists.

### P2-3 · Units — BLOCKED (G-O7, G-O14)
- **Goal:** §5.3 units paragraph (Y25).
- **Why blocked:** the conversion engine (pint or a prefix table) is in O7; whether an unknown unit is an error is O14.
- **When unblocked, the card is:** shipped units list (symbol, quantity, SI
  prefixes) beside `dimensions.yaml`; the closed variant list (`Ω`→`ohm`,
  `°C`→`degC`, `µ`→`u`, `l`/`L`); no `C`, no `sec`; incompatible units error;
  dB/dBm do not convert without a reference; projects add units with a
  quantity and cannot redefine or alias. Tests in `tests/test_config/test_units.py`.

### P2-4 · Bands as covered subsets — BLOCKED by P2-3
- **Goal:** §5.2, Y34 (replaces first-match).
- **Why blocked:** the overlap check is "exact (standard units, decimals)", which needs P2-3's conversion.
- **When unblocked, the card is:**
  - `src/testerkit/models/capability.py`: a pairwise check on every band list
    (`Signal.bands`, `Condition.bands`, `Control.bands`, `Attribute.bands`,
    `Capability.bands`, and `MeasurementLimitConfig.bands`): each pair is
    disjoint, or one is inside the other; a partial overlap or identical rows
    is a `ConfigError` naming the overlapping region and the fixes.
  - one lookup function `innermost_band(bands, params)` replacing first-match
    in `PartCharacteristic.get_spec_at` and `sidecar.resolve_limit`.
  - gap rules: planned vector in a gap = load error; at run time the step is
    ERRORED; in matching the result is "unspecified" (warning outside
    production, error in production).
  - every `when:` name used anywhere in a list needs a value source.
  - whether `PointSpec` / `ListSpec` stay as `when:` value forms is not stated in the design ("a bound, a single value or a list") — ask before starting.

---

## 8. Phase 3 — Sequences

Starts only after P0-5 reports all three criteria passed. Cards use the route
P0 proved; where a card says "the proven route" read the P0-5 entry in the
progress log. **Phase 3 cannot ship before G-O18 and G-O5 are answered.**

Interim rule until P12-1: an item that came from a sequence never reads a
sidecar. Bare runs keep reading sidecars until P12-1 removes them.

### P3-1 · Sequence models — sonnet — key name BLOCKED (G-O18)
- **Goal:** §3.1, §3.2, §3.4, Y12–Y14, Y21, Y46.
- **Change:** `src/testerkit/models/test_config.py` — move the seven marker
  fields (`limits`, `sweeps`, `mocks`, `characteristics`, `connections`,
  `retry`, `prompts`) into a new base `MarkerFields(BaseModel)`
  (`extra="forbid"`); `TestEntry(MarkerFields)` keeps `runner` and `tests`.
  No behaviour change to `TestEntry`.
- **Create:** `src/testerkit/models/sequence.py`:
  - `ParamRef(BaseModel)`: one field `param: str` (`extra="forbid"`) — the `{param: name}` form.
  - `SequenceStep(MarkerFields)`: `id: str`; exactly one of `test: str | None`
    and `sequence: str | None` (validator; ‡ `step '<id>' needs exactly one of 'test' or 'sequence'.`);
    `params: dict[str, Any]`; `requires: list[str]`;
    `on_fail: Literal["continue", "stop"] | None`; `roles: dict[str, str]`.
    `sweeps` on a step may hold `ParamRef` where a list or a list element goes.
  - `SequenceConfig(BaseModel)`: `id: str`; `params: dict[str, Any]` (the
    declared interface with defaults); `sweeps: list[SweepEntry]`;
    `on_fail: Literal["continue", "stop"] = "continue"`; the step list under
    the key G-O18 names, typed `list[SequenceStep]`; validator: step ids unique
    (‡ `step id '<id>' appears twice in sequence '<seq>'; ids must be unique.`).
- **Not added:** `gate` (G-O8), `skip` (profile-only, P5-1), any phase or
  environment field (§4: "Sequences carry no phase").
- **Tests:** `tests/test_config/test_sequence_models.py` — the §1 example file
  validates; duplicate id; both/neither of test/sequence; unknown key rejected.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_sequence_models.py tests/test_config/test_models.py -q`
- **Docs:** regenerate reference docs (`models.md`).
- **STOP if:** moving the fields changes `TestEntry`'s JSON schema (compare `TestEntry.model_json_schema()` before and after; they must be equal apart from `$defs` ordering).

### P3-2 · Sequence file kind in the store — sonnet
- **Goal:** §3.1; ground rule 5.
- **Change:**
  - `src/testerkit/utils/paths.py`: `get_sequence_paths(project_root)` beside `get_station_paths`.
  - `src/testerkit/store.py`: `load_sequence(path)` (uses `_validate_with_filename_id`), `get_sequence(id)`, `list_sequences()`, built on `_get_by_id` / `_list_all`; `FILE_LOADERS["sequence"]`; `detect_file_type` returns `"sequence"` for a mapping that has the step-list key and no `instruments`; `__all__`.
  - `src/testerkit/schema_export.py`: `FileType`, `SCHEMA_MAP["sequence"] = SequenceConfig`, `GLOB_MAP["sequence"] = ["sequences/**/*.yaml"]`.
  - `ProjectConfig` (`models/project.py`): `default_sequence: str | None = None`.
- **Behaviour:** generators expand in `_read_yaml` (P1-3) before validation.
  A `{param: name}` mapping is left in place for P3-3 to resolve.
  A `{param: …}` **inside a generator's arguments** is rejected with (‡)
  `{param:} inside a generator argument is not supported.` — pending G-O7.
- **Broken files:** `list_sequences` does not swallow load errors (it must not use `_list_all`'s silent skip): a broken sequence file raises. Write a small strict variant `_list_all_strict` and use it here; do not change `_list_all`.
- **Tests:** `tests/test_config/test_sequence_store.py` — load, id/filename mismatch, list, broken file raises, `testerkit validate sequences/x.yaml` detects the kind. Use a `tmp_path` project root (no daemon is involved in loading YAML).
- **Run:** `timeout 300 uv run pytest tests/test_config/test_sequence_store.py tests/test_schemas.py -q`
- **Docs:** regenerate reference docs (`configuration.md`).
- **STOP if:** `detect_file_type` cannot tell a sequence from another kind by keys alone.

### P3-3 · Sequence load checks — sonnet
- **Goal:** §3.4, §3.5, §3.6 (load errors only), Y13, Y19, Y21.
- **Create:** `src/testerkit/execution/sequences.py` (runner-neutral, like
  `execution/profiles.py`) with `class SequenceError(Exception)` and
  `resolve_sequence(sequence: SequenceConfig, *, signatures: dict[str, StepSignature]) -> ResolvedSequence`.
  `StepSignature` (model): argument names with/without defaults for a step's
  test. `ResolvedSequence` (model): ordered `ResolvedStep` list with params and
  sweeps fully resolved (no `ParamRef` left).
- **Checks, each a `ConfigError` with file, step id and field (texts ‡):**
  1. `{param: x}` where `x` is not a declared sequence param: `unknown param 'x'; declared params: a, b.`
  2. A name in both `params` and `sweeps` at one level: `'vin' is in both params and sweeps of step 'rail'; a name can have only one source.`
  3. A `params`/`sweeps` name that is not an argument of the step's test: `test_rail has no argument 'vni'; accepted names: vin, load.`
  4. A test argument (not a pytest fixture) with no source and no code default: `argument 'load' of step 'rail' has no value: add it to params or sweeps, or give it a default in code.`
  5. `{param:}` type check: the declared default's type must match where it is used (a list where a whole sweep list is expected; a scalar for a list element or a `params` value).
  6. After resolving: the equal-length check per layer (reuse `SweepEntry`).
  7. `requires`: an id that does not exist, an id later in the sequence, a cycle.
- **Warnings (`ConfigWarning`):** a declared sequence param that no step binds; a sequence-level sweep name that no step binds (§3.4 "unbound declared param or loop value is a warning").
- **Reuse:** `SweepEntry` validation; `ConfigError`.
- **Tests:** `tests/test_execution/test_sequence_resolve.py` — one case per check and per warning; pure unit tests with hand-built `StepSignature`s.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_resolve.py -q`
- **STOP if:** check 4 cannot tell a fixture from a plain argument without the pytest session — then move check 4 to P3-5 and say so in the report.

### P3-4 · `--sequence` and when a sequence applies — sonnet
- **Goal:** §3.8, Y21 B5, Y30.
- **Change:** `src/testerkit/pytest_plugin/hooks.py` `pytest_addoption`: add
  `--sequence` (help: `Sequence id (sequences/<id>.yaml).`). Add
  `resolve_active_sequence_id(config, project) -> str | None` in
  `execution/sequences.py`: `--sequence` if given; else `default_sequence` when
  the command line named no test paths; else `None`. Add
  `get/set_active_sequence` to `src/testerkit/execution/_state.py` following
  the existing ContextVar pattern there.
- **Errors (‡):** unknown id → `Unknown --sequence='buk'; available: buck, boost.`
- **Tests:** `tests/test_execution/test_sequence_selection.py` (pytester): flag wins; `default_sequence` applies with no paths; a path on the command line means no sequence even when `default_sequence` is set; unknown id.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_selection.py -q`
- **Docs:** regenerate reference docs (`pytest-native.md`).
- **STOP if:** "no test paths given" cannot be read from `config.invocation_params` — report what is available.

### P3-5 · Collect a sequence and apply step fields — sonnet
- **Goal:** §3.1, §3.2; override order "code default < … < step" (§1).
- **Change:** `src/testerkit/pytest_plugin/hooks.py` — port the proven route
  from the spike for collecting step items. For each step item build a
  `TestEntry` from the step's marker fields (explicit keyword construction, as
  `flatten_profile_chain` does today) and call the existing
  `apply_entry_markers(item, entry)`. In `_cascade_for_item` and
  `_cascade_parametrize_for_metafunc`, when the item belongs to a sequence, use
  the step's entry instead of the sidecar; the profile layer stays where it is
  until P5-1.
- **Reuse:** `apply_entry_markers`, `enforce_no_inline_stacking`, `_translate_retry_markers`, `parametrize_calls_for_entry`.
- **Behaviour:** values replace: a step's `limits` entry for a measurement replaces the marker's entry for that measurement (today's `_merge_entry_into` rule; do not change it).
- **Tests:** `tests/test_execution/test_sequence_collect.py` (pytester, unique `--uut-serial`): the §1 example runs and passes; a step limit overrides an inline `testerkit_limits` value; a step `retry` reruns; a step `mocks` applies; `test:` naming a missing file or function is a usage error naming the step id.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_collect.py tests/test_execution/test_pytest_native_plugin.py tests/test_execution/test_markers_sidecar.py -q`
- **STOP if:** the port needs anything P0-5 did not list.

### P3-6 · Step identity in the data — BLOCKED (G-O5)
- **Goal:** §7 "Step instances get their own identity"; §10 item 1.
- **When unblocked:** if the answer is "reuse `step_path`", port P0-2's change
  to `_build_collected_items` and to the step name passed to
  `RunScope.start_step`. If the answer is "new `step_id` column", add it
  beside `step_path` in `StepStarted`/`StepEnded` (`events.py`),
  `RUN_ROW_SCHEMA` (`schemas.py`), `_row_helpers.py`, the daemon tables and
  `StepRow` — additive and nullable.
- **Tests:** `tests/test_execution/test_sequence_step_identity.py` — the P0-2 pass criteria, read through `StepsQuery`; a bare run's steps are unchanged.

### P3-7 · `params` and the `testerkit_params` marker — sonnet
- **Goal:** §3.4, Y13, Y21; §7 (params recorded on every measurement).
- **Change:**
  - `hooks.py` `pytest_configure`: register marker
    `testerkit_params(**kwargs): Fixed argument values for this test.`
  - `markers.py`: add `"testerkit_params"` to `TESTERKIT_MARKER_NAMES`; `apply_entry_markers` gains no new field — step params are delivered by P3-5's item construction through the proven route.
  - Deliver values with the proven route (P0-3) for both a step's `params` and an inline marker.
  - `hooks.py` `_step_vector_for_item`: merge the item's fixed params into the returned `inputs` (sweep values win on a name clash; P3-3 already forbids the clash).
- **Order:** code default < `testerkit_params` marker < step `params` (§1; profile and command line come in P5-1).
- **Tests:** `tests/test_execution/test_sequence_params.py` — marker overrides a default; step overrides the marker; an argument with no default gets a step value; the value appears in the step's `inputs` via `StepsQuery`/`MeasurementsQuery`; class-level `testerkit_params` applies to every method (§3.3).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_params.py -q`
- **Docs:** `docs/reference/pytest/markers.md` (new marker), via P11.
- **STOP if:** recorded params need a name other than the existing `inputs` (open row O13 is about that name; this card records into `inputs` because that is where sweep values already go).

### P3-8 · Sweeps on a step and on a whole sequence; vector preview — sonnet
- **Goal:** §3.5, Y6, Y12.
- **Ask first (coordinator → owner):** must a sequence-level sweep name also
  be declared in the sequence's top-level `params:`? The design does not say
  (gate G-SWEEPKEY). Do not start the sequence-level half until answered; the
  step-level half is unaffected.
- **Change:** `hooks.py` `pytest_generate_tests` — for a sequence item, step
  `sweeps` are the inner layers (same path as inline function-level sweeps).
  Sequence-level `sweeps` are the outer layers: the whole sequence runs once
  per outer value, and a value reaches a step only through that step's own
  `{param: name}` binding (principle P8, §3.4). Order the items by outer
  values, then step order, the way `_reorder_class_sweep_items` orders a class.
  Add `vector_preview(layers) -> str` in `execution/sequences.py` returning the
  design's form exactly: `vin(3) × load(2) = 6 vectors, outer: vin`.
- **Behaviour:** a test that takes `vectors` runs once and walks them (existing); otherwise one item per vector (existing). Retry applies per pass (existing `flaky` translation).
- **Tests:** `tests/test_execution/test_sequence_sweeps.py` — step sweep of 3 gives 3 vectors; two layers multiply outer to inner; sequence-level sweep of 2 runs both steps twice in sequence order (a, b, a, b); a `vectors`-taking test gets one item; preview text for one, two and paired layers.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_sweeps.py tests/test_execution/test_vectors_fixture.py tests/test_execution/test_class_step_containers.py -q`
- **STOP if:** a sequence-level sweep needs a container row like the class container (`_ensure_class_container`) — report; the group row is specified only for sub-sequence calls (P4-4).

### P3-9 · Bare-run notice — sonnet
- **Goal:** §3.8, Y29, Y30.
- **Change:** `hooks.py` `pytest_report_header` — when no sequence is active
  append exactly one line:
  - no sequence files: `Running without a sequence.`
  - sequence files exist: `Running without a sequence. Available: <ids> — use pytest --sequence <name>`
  `<ids>` is the comma-separated sorted list from `list_sequences()`.
- **Not a warning:** do not use `warnings.warn`. One line per session, never per test.
- **Tests:** `tests/test_execution/test_sequence_selection.py` — both texts verbatim; no line when `--sequence` is given; line count is one with 3 tests collected.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_selection.py -q`
- **STOP if:** a multi-site orchestrator prints the header once per child; then print only when `is_multi_site_worker()` is false and report.

### P3-10 · Step `roles:` — sonnet
- **Goal:** §3.2, §6d "Roles are the aliases", Y46.
- **Change:**
  - `hooks.py` `pytest_runtest_setup`: for a sequence item call
    `set_current_step_aliases(step.roles)` instead of `{}`.
  - Role fixtures (`_InstrumentFixtures` in `pytest_configure`): make them
    function-scoped and return `instruments.get(get_current_step_aliases().get(r, r))`.
  - `InstrumentAccessor` (`execution/accessors.py`) already honours the map; no change.
  - Load check in `resolve_sequence` (P3-3 module): each `roles` value is a role
    on the active station; each key is an argument name of the step's test.
- **Errors (‡):** `step 'rail_b': roles maps 'dmm' to 'dmm3', which is not a role on station 'bench-a'; roles: dmm, dmm2, psu.` / `step 'rail_b': roles names 'dmn', which test_rail does not use; its role arguments: dmm.`
- **Remove:** the comment block and the two `set_test_node_*({})` calls in `pytest_configure` that describe deleted sequences, together with `get/set_test_node_aliases`, `get/set_test_node_configs` in `_state.py` if nothing else reads them (check with grep).
- **Tests:** `tests/test_execution/test_sequence_roles.py` — the design's two-meter example: one test, two steps, `roles: {dmm: dmm2}` on the second; each step reads its own mock meter (different `mock_config` values); `instrument("dmm")` inside the test follows the map; both load errors.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_roles.py tests/test_execution/test_class_container_reservation.py tests/test_plugin_fixtures.py -q`
- **STOP if:** making role fixtures function-scoped breaks class-container reservations (`_class_scoped_instrument_roles`) or any existing test — report the failure; do not add a second fixture set.

---

## 9. Phase 4 — Flow control and sub-sequences

### P4-1 · `requires` — sonnet
- **Goal:** §3.6, Y8, Y19.
- **Change:** `execution/sequences.py`: `required_closure(resolved, selected_ids) -> list[str]` (transitive, in sequence order). `hooks.py` `pytest_collection_modifyitems`: after pytest's own `-k` deselection, add back every required step of each remaining step (keep sequence order). At run time, in `pytest_runtest_setup`, when any required step did not pass in this run, call `pytest.skip` with the reason.
- **Skip reason (‡):** `requires '<id>', which <failed|was skipped|errored>`.
- **A required sub-sequence call** must pass whole: every inner step passed.
- **Load errors:** already in P3-3 (missing id, later step, cycle).
- **Tests:** `tests/test_execution/test_sequence_requires.py` — `-k b` runs `a` then `b` when `b` requires `a`; transitive; failed `a` → `b` SKIPPED with the reason text; an earlier run's pass does not count (run twice, second run with `-k b` still runs `a`).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_requires.py -q`
- **STOP if:** re-adding deselected items needs private pytest API; report the hook order you observed.

### P4-2 · `on_fail` — sonnet
- **Goal:** §3.6, Y20.
- **Change:** `hooks.py` `pytest_runtest_makereport` — when a sequence step's
  final outcome (after retries) is failed or errored and its effective
  `on_fail` is `stop`, set `item.session.shouldstop` to (‡)
  `step '<id>' failed and on_fail is stop`. Effective value: step value, else
  sequence value, else `continue`.
- **Behaviour (design):** the current step finishes, teardown runs, unstarted steps are recorded not-started (existing `_append_not_started` path driven by `StepsDiscovered` — do not add a new mechanism).
- **Tests:** `tests/test_execution/test_sequence_on_fail.py` — default continues; `stop` on step 2 of 4 leaves steps 3–4 not-started in `StepsQuery`; `stop` waits for retries (a step with `retry: {max_retries: 1}` that passes on rerun does not stop); sequence-level `stop` with a step-level `continue` continues.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_on_fail.py tests/test_execution/test_outcome_cascade.py -q`
- **STOP if:** not-started steps do not appear without new code.

### P4-3 · `gate:` — BLOCKED (G-O8)
- **Goal:** §3.6, Y20: an operator prompt in the `PromptConfig` shape before a step; declined → run TERMINATED, cleanup runs.
- **When unblocked:** the key's home is the answer to O8. Use `testerkit.prompts.ask`; a declined confirm ends the run through the same path `pytest_keyboard_interrupt` uses to finalize a terminated run. Tests in `tests/test_execution/test_sequence_gate.py` with a registered prompt handler (`set_prompt_handler`).

### P4-4 · Sub-sequences — sonnet
- **Goal:** §3.7, §3.4 (interface), §3.5 (sweeps on a call), Y21.
- **Change:** `execution/sequences.py` `resolve_sequence`: a step with
  `sequence: <id>` loads that sequence (`store.get_sequence`), checks the
  call's `params` keys are declared in the called sequence (‡
  `step 'cal' passes 'vmax' to sequence 'trim', which does not declare it; declared params: vin, load.`),
  checks call `sweeps` keys are declared params, resolves inner `{param:}`
  against (declared default < caller value), and expands inner steps with ids
  `call_id/step`. Recursion guard: a sequence calling itself, directly or not,
  is a load error. `hooks.py`: inner items carry the path id; open one group
  step row per call, reusing the class-container mechanism
  (`_ensure_class_container` / `_close_open_class_container` /
  `_stamp_container_outcome`) keyed by the call id instead of a class.
- **Not in this card:** a YAML step calling a class (G-O7).
- **Behaviour:** `on_fail: stop` inside a call ends the run unless the calling step says `continue` (§3.6). Every measurement in the call records the call's params and loop values in `inputs` (extend P3-7's merge).
- **Tests:** `tests/test_execution/test_sequence_calls.py` — a call with params; undeclared param error; sweep on a call runs the inner steps once per value; group row with children in `StepsQuery.tree_for_run`; inner ids are `call/step`; `on_fail` both ways; self-call error; `requires` naming a call (P4-1) passes only when all inner steps pass.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_calls.py tests/test_execution/test_class_step_containers.py -q`
- **STOP if:** the class-container code cannot be keyed by something other than a class without changing its behaviour for classes (it is a load-bearing mechanism; list its behaviours before touching it).

---

## 10. Phase 5 — Profiles, phase, phase policy

### P5-1 · Profile file shape — sonnet — `limits` grain BLOCKED (G-O10)
- **Goal:** §4, Y7, Y16, Y17, Y18, Y35.
- **Change:** `src/testerkit/models/project.py` `ProfileConfig`:
  - stop inheriting `TestEntry`; it becomes a `BaseModel` (`extra="forbid"`).
  - fields: `description`, `runner`, `verify_requires_limit`, `station_type`,
    `fixture` (all unchanged); new `sequences: list[str]`,
    `steps: dict[str, ProfileStep]`, `test_phase: str | None`,
    `on_fail: Literal["continue", "stop"] | None`.
  - `ProfileStep(MarkerFields)`: a profile may change any step field (§4), so
    it carries the same fields as `SequenceStep` except `id`, `test` and
    `sequence` — that is `params`, `requires`, `on_fail`, `roles` and the
    marker fields — plus `skip: bool = False`. Every field is optional; a field
    the profile does not write leaves the step's value alone
    (use `model_fields_set` to tell "not written" from "written empty").
  - removed: `facets`, `extends`, the top-level marker fields, `tests`.
  - validators: `steps` present → `sequences` required (‡ `profile '<name>' has steps but no sequences list.`).
  - `execution/profiles.py` `PytestRunner`: remove `markexpr` and `keyword`; a profile carrying either gets (‡) `profiles cannot use '<key>'; select steps with a sequence and skip: true.`
- **Change:** `execution/sequences.py` `apply_profile(resolved, profile) -> ResolvedSequence`:
  values replace, per field; every step key (a step id, or `call_id/step`)
  must exist in **each** listed sequence (‡ `profile 'production' overrides step 'rial', which is not in sequence 'buck'; steps: rail, ripple.`); `skip: true` → the step is SKIPPED with reason (‡) `skipped by profile '<name>'`; `skip` on a step another step requires is a load error (‡ `profile '<name>' skips 'a', but 'b' requires it.`); a profile cannot add or reorder steps (there is no key for it — nothing to build).
  After applying, re-run P3-3's checks (the design: "re-checked per profile").
- **Blocked part:** whether a profile's `limits` for a step replaces the step's whole `limits` mapping or one measurement's entry is G-O10. Until answered, a profile step with `limits` is rejected with (‡) `profile overrides of step limits are not available yet.`
- **Also rejected until G-T3:** a top-level `params` key on a profile (it is not a field, so `extra="forbid"` rejects it).
- **`store.load_project`:** keep loading `profiles/*.yaml` into `ProjectConfig.profiles` (unchanged).
- **Delete:** `flatten_profile_chain`, `_merge_test_entries`, `_clone_test_entry`, `collect_profile_facet_keys`, `facet_key_to_cli_flag`, `collect_facet_flags_from_config`, the facet branches of `resolve_active_profile`, `resolve_default_profile`'s facet text, `compose_filter_expr`, `apply_profile_addopts_env`'s facet scan (keep its `addopts` handling), `find_unmatched_profile_keys` and `_warn_unmatched_profile_keys` (replaced by the load error above), `get/set_active_facets`, the facet loop in `pytest_addoption`, `profile_facets` in `execution/metadata.py` and `_build_run_metadata`.
- **Tests:** replace `tests/test_execution/test_profile_facets.py` with `tests/test_execution/test_profiles.py`: non-step profile without `sequences`; `steps` without `sequences` error; unknown step id error; per-field replace of `sweeps`, `params`, `retry`, `mocks`, `on_fail`; `skip: true` → SKIPPED with reason; skip of a required step error; `extends:` / `facets:` / `markexpr` rejected; `--part` facet crash no longer reachable. Update `tests/test_execution/test_phase_wiring.py` and `test_verify_cascade.py` for the removed cascade layer.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_profiles.py tests/test_execution/test_phase_wiring.py tests/test_execution/test_verify_cascade.py tests/test_execution/test_required_inputs.py -q`
- **Docs:** regenerate reference docs; `docs/how-to/execution/profiles.md` rewrite in P11-2.
- **STOP if:** anything outside the delete list still needs facets or `extends` (UI pages are P10-4; the `testerkit-profiles` skill is P11-4).

### P5-2 · Profile selection — sonnet
- **Goal:** §4 "Selection", Y17.
- **Change:** `execution/profiles.py` `resolve_active_profile(profile_name, project)` — name lookup only. `resolve_default_profile`: `--test-profile`, else `default_profile`, else none; **no error** when profiles exist and none is selected (the facet-era error goes). A profile whose `sequences` list does not include the active sequence is an error (‡ `profile 'production' is for sequences buck, boost; the active sequence is 'ldo'.`); a profile with no `sequences` applies to any run.
- **Tests:** in `tests/test_execution/test_profiles.py` — name; default; `--no-test-profile`; unknown name lists known names (existing text); sequence mismatch.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_profiles.py -q`
- **STOP if:** `--no-test-profile` has no remaining purpose after this change — report; do not remove it (the design does not mention it).

### P5-3 · Phase of a run — sonnet — reason field BLOCKED (G-REASON)
- **Goal:** §4 "Phase of a run", Y18 C6, Y35.
- **Change:** `execution/profiles.py` — new
  `resolve_requested_phase(profile, flag_or_env) -> str | None`: the profile's
  `test_phase`, else the flag/env value; both set and different is an error (‡
  `profile 'production' sets test_phase=production but --test-phase=validation was given; remove one.`).
  `resolve_test_phase` returns the phase **and** the demotion reason
  (`"mock instruments"` / `"uncommitted changes"` / `None`) as a small model
  `ResolvedPhase(test_phase, demoted_from, reason)`. Update its three callers:
  `pytest_sessionstart` and `_warn_method_mocks_in_non_dev_phase` in
  `hooks.py`, and `_build_run_metadata` in `pytest_plugin/__init__.py`
  (confirm with `timeout 300 grep -rn "resolve_test_phase" src`).
- **Blocked part:** writing the reason into the run record needs the field name (G-REASON). Until then the reason is printed in the session header only: (‡) `testerkit: test_phase=development (requested production; demoted: uncommitted changes)`.
- **Tests:** `tests/test_execution/test_phase_and_mocks.py` — profile phase used; flag used; conflict error; same value in both is fine; demotion reasons; header line.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_phase_and_mocks.py -q`
- **STOP if:** the lazy import of `is_git_clean` (kept for test patching) has to change.

### P5-4 · `phases:` policy block and guardband — sonnet
- **Goal:** §6 "Phase policy", Y26, Y28.
- **Change:** `models/project.py`: `PhasePolicy(BaseModel)` with
  `guardband_pct: float | None = None` (and `calibration`, added in P7-5);
  `ProjectConfig.phases: dict[str, PhasePolicy]`. The run's resolved phase
  selects the policy. The `part` fixture (`pytest_plugin/__init__.py`) takes
  its guardband from: `--guardband` when given, else the phase policy, else 0.
  Change `--guardband`'s default from `"0"` to `None` so "not given" is
  detectable. `--guardband` lower than the phase value is an error (‡
  `--guardband=2 is looser than the production policy (5); it may only tighten.`).
- **Not added:** `tur_min` (O6).
- **Leave alone:** per-limit `guardband_pct` on `MeasurementLimitConfig` (O16) and the dead `getattr(profile, "guardband_pct", …)` read in `sidecar.resolve_limit` — report it; do not fix it here.
- **Tests:** `tests/test_execution/test_phase_policy.py` — production policy 5 % narrows a part-derived limit; development has none; `--guardband=10` tightens; `--guardband=2` errors in production; no `phases:` block behaves as today.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_phase_policy.py tests/test_execution/test_limits.py -q`
- **Docs:** regenerate reference docs; `docs/how-to/execution/limits.md` via P11.

### P5-5 · Command-line overrides stay last — haiku
- **Goal:** §1 override order ("… < profile < command line").
- **Do:** no new flags. Add one test file proving the order end to end with what exists: `tests/test_execution/test_override_order.py` — code default < `testerkit_params` < sequence default < calling step < step < profile, for `params`; and `--fixture` beats the profile's `fixture` (existing behaviour in `find_fixture_file`).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_override_order.py -q`
- **STOP if:** any step in the order fails — report which; fix nothing.

---

## 11. Phase 6 — Part identity, prompts, local files, fixture serial

### P6-1 · Part identity: one input — sonnet
- **Goal:** §6a, Y31. Independent of the prototype.
- **Change:**
  - `hooks.py` `pytest_addoption`: remove `--part`.
  - `store.py`: `find_part(part_number, revision, *, project_root) -> Part | None`
    and `list_parts_strict()` — a part file that fails to load raises (not
    skipped); two files claiming the same (part number, revision) is a load
    error; a file's part number is `part_number` else its `id`; `revision`
    present = that revision only, absent = all revisions; part number match is
    case-insensitive, then revision.
  - `pytest_plugin/__init__.py`: the `part` fixture and `_autodiscover_part`
    call `find_part`. Nothing given and exactly one part file → use it and add
    a session header line (‡ `testerkit: part <part number> (parts/<file>) — the only part file`).
    Several and nothing given → error in development listing the part numbers;
    in other phases the prompt comes from P6-3 (until P6-3 lands: the same error).
  - The run records the part file's spelling of the part number: set
    `uut_part_number` from the matched `Part`, in `execution/metadata.py` `build_run_metadata`.
  - `api/runner.py` `_run_tests`: pass `--uut-part-number=<part number>` instead
    of `--part=`; `api/models.py` `LaunchRequest.part_id` → `uut_part_number`;
    `ui/pages/launch.py` sends the part number.
  - `execution/connections.py`: the message that says `--part=<id-or-path>` names `--uut-part-number`.
- **Errors (‡):** `--part` now fails as an unknown option (pytest's own error); add nothing. Duplicate: `parts/a.yaml and parts/b.yaml both claim part number 'BUCK-3V3' revision 'B'.` Broken file: the loader's error with the file path.
- **Tests:** rewrite `tests/test_execution/test_part_resolution.py` — case-insensitive match; revision match; revision-less file serves all revisions; duplicate error; broken file error; single-file use with the header line; several-files error in development; recorded spelling; id-only file records its id as the part number. Update `tests/test_api/` runner test and `tests/test_uut_options.py`.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_part_resolution.py tests/test_uut_options.py tests/test_api -q`
- **Docs:** regenerate reference docs; pages that show `--part` (11 pages: find with `timeout 300 grep -rln -- "--part" docs --include=*.md`) via P11; skills `testerkit-profiles`, `testerkit-parts`.
- **STOP if:** `testerkit metrics --part` (`cli/metrics.py`) is confused with this flag — it is a different command's filter and is not touched.

### P6-2 · Machine-local files — BLOCKED (G-LOCAL)
- **Goal:** §6, Y9, Y33, Y39.
- **When unblocked:** extend `GlobalConfig` (`models/global_config.py`) with the
  two named keys; create `LocalState` (`models/local_state.py`) for
  `.testerkit/local.yaml` with `data_dir`, `recent`, and the per-role address
  shape; `store.load_local_state` / `save_local_state`; add `.testerkit/` to
  the project `.gitignore` written by `testerkit init`; a local address
  overrides only a role's `resource` (never `instrument_id` or `serial`);
  a session header banner lists every local override in effect. Tests prove a
  local file never changes a limit or a verdict.

### P6-3 · Identity values resolve once, through one prompt path — sonnet
- **Goal:** §6b, Y32.
- **Change:** new `resolve_identity_inputs(config, project, phase)` in
  `execution/profiles.py`, called from `pytest_sessionstart` **after** the UI
  prompt handler is registered. It replaces `prompt_for_serial`
  (`pytest_plugin/helpers.py`, delete) and moves `install_session_inputs` out
  of `pytest_configure` into the same call.
- **Behaviour (all from §6b):** per value: flag → env → prompt via
  `testerkit.prompts.ask`. Development never prompts: a missing value is an
  error listing the choices. Other phases: serial always (one per site);
  part number / revision only when ambiguous (P6-1); every `required_inputs`
  entry always. Order: operator, part number, revision, lot, other inputs,
  serial last. Headless (`PromptUnavailableError`): error naming the flag and
  the env var. Auto-confirm never supplies an identity value: when
  `TESTERKIT_AUTO_CONFIRM` is set and an identity value is missing, raise the
  headless error instead of taking a choice.
- **Reuse:** `required_input_key_to_cli_flag`, `required_input_key_to_env_var`, `prompts.ask`, `PromptConfig`, `CLIUUTProvider` / `EnvironmentUUTProvider` for the env names.
- **Errors (‡):** `UUT serial is required for test_phase 'production': pass --uut-serial or set TESTERKIT_UUT_SERIAL.`
- **Tests:** rewrite `tests/test_execution/test_required_inputs.py` and the serial cases in `tests/test_uut_options.py`: development with a missing required input errors and never calls the handler; production prompts in the stated order (record the handler's call order); auto-confirm does not answer a serial; the operator typed at a prompt is recorded as `operator_id`; multi-site asks one serial per site.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_required_inputs.py tests/test_uut_options.py tests/test_execution/test_prompt_fixture.py tests/test_dialogs -q`
- **STOP if:** the `--uut-serial` default `UUT001` must change to detect "not given" — report; changing a default is visible behaviour.

### P6-4 · Recent inputs — BLOCKED (G-LOCAL, needs P6-2)
- **Goal:** §6b, Y33.
- **When unblocked:** prompts offer the last 3 values per field, newest first, plus "Enter new"; never for serials; stored under `recent:` in `.testerkit/local.yaml`; read only when a prompt is shown; no expiry key; the UI dialog shows the same list as a dropdown.

### P6-5 · Fixture serial — sonnet
- **Goal:** §6e, Y45; §7.
- **Change:**
  - `models/test_config.py` `FixtureConfig`: `serialized: bool = False`.
  - `hooks.py` `pytest_addoption`: `--fixture-serial`. Env var `TESTERKIT_FIXTURE_SERIAL` (name follows the existing `TESTERKIT_UUT_*` pattern; the design says only "env").
  - `resolve_identity_inputs` (P6-3): asked only when the selected fixture has `serialized: true`, never in development, same flag → env → prompt rule as the unit serial; never offered from a recent list.
  - Data: `fixture_serial_number` beside every `fixture_id` on the run path —
    `RunStarted` (`data/events.py`), `TestRun` (`data/models.py`),
    `_emit_run_start_events`, `execution/metadata.py`, `RunParquetRow` and
    `run_context_from_run_started` (`data/backends/_row_helpers.py`),
    `RUN_ROW_SCHEMA` (`data/schemas.py`), the `runs_materialized` table and its
    in-flight twin (`data/_runs_duckdb_daemon.py`, `data/live_rows.py`),
    `data/read_models.py`, `RunRow` (`analysis/runs_query.py`). Find every site
    with `timeout 300 grep -rn "fixture_id" src/testerkit/data src/testerkit/analysis src/testerkit/execution`.
    Additive and nullable; no schema version bump (`schema_versions.py` rule).
- **Not a `required_inputs` entry.** No check that a read-back fixture ID matches — that is an ordinary test step (§6e).
- **Tests:** `tests/test_execution/test_fixture_serial.py` — serialized fixture in production with the flag records the value (read back through `RunsQuery`); missing in production headless errors naming the flag and env var; development never asks; unserialized fixture ignores it; `tests/test_conventions.py::test_inflight_schemas_carry_materialized_data_columns` stays green.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_fixture_serial.py tests/test_conventions.py tests/test_read_models.py tests/test_runs_query -q`
- **Docs:** regenerate reference docs (`event-types.md`, `models.md`, `configuration.md`, `pytest-native.md`, `query-api.md`); `docs/reference/data/parquet-schema.md`; `docs/concepts/configuration/fixtures.md`.
- **STOP if:** old parquet without the column does not read back with a null (the additive rule fails) — report before changing anything.

---

## 12. Phase 7 — Stations, assets, instrument identity

P7-1 to P7-4 do not depend on the prototype. P7-6 needs P5-4.

### P7-1 · Verify nested-struct null-fill before building — sonnet
- **Goal:** §6d last paragraph: "null-fill across old/new parquet to be verified before building" (Y43).
- **Do (test only, no product change):** `tests/test_data/test_instrument_struct_additive.py` — write one run parquet with today's `_INSTRUMENT_STRUCT`, then a second with a struct that has two extra nullable string fields; read both through the runs daemon path (`RunsQuery`, and the `instruments_materialized` table via the existing instruments query used by `tests/test_data/test_instruments_per_step.py`). Use `ParquetBackend(data_dir=tmp_path)` for the two files if the test needs isolated files (allowed by the test convention) and unique `run_id`s.
- **Pass:** both runs read back; the old run's two new fields are null; no error from `union_by_name`; the daemon's `ALTER TABLE instruments_materialized ADD COLUMN IF NOT EXISTS` path adds the columns.
- **Fail → STOP and report.** P7-5's at-rest part then needs a schema-epoch decision from the owner.
- **Run:** `timeout 300 uv run pytest tests/test_data/test_instrument_struct_additive.py -q`

### P7-2 · Station role keys `instrument_id` and `serial` — sonnet
- **Goal:** §6d "Role keys", Y39, Y40, Y43.
- **Change:**
  - `models/station.py` `StationInstrumentConfig`: rename `catalog_ref` → `instrument_id`; add `serial: str | None = None`. `driver` stays optional. `type` stays.
  - `models/instrument.py` `InstrumentRecord`: remove `catalog_ref`; `instrument_id` becomes `str | None` and holds the catalog id; add `pinned_serial: str | None`.
  - Every reader of `catalog_ref` — 15 files, find with `timeout 300 grep -rln "catalog_ref" src/testerkit`: `connect.py`, `store.py` (`resolve_catalog_ref` keeps its name; it resolves a catalog id), `instruments/loader.py`, `instruments/pool.py` (`_resolve_driver_class`: role `driver` → catalog entry `driver`, unchanged order), `matching/service.py`, `mcp/tools.py`, `mcp/server.py`, `ui/pages/designer/*`, `ui/pages/instruments/new.py`, `models/catalog.py`.
  - The two places that set `instrument_id=role` (`instruments/loader.py` `resolve_station_instruments`, `connect.py`) set it from the role's `instrument_id` key instead.
  - YAML by hand: station files under `examples/` and templates in `init.py` / `mcp/tools.py`.
- **Ask first:** `CalibrationWarning`, `InstrumentDisconnected`, `InstrumentReserved` and `InstrumentReleased` also have an `instrument_id` field that carries the role name today. The design names only the run instrument entry. Do not change those four events without an answer.
- **Errors (‡):** a station role with `catalog_ref:` → `'catalog_ref' was renamed. Use 'instrument_id'.` (a `before` validator, as P1-6 does for `min`).
- **Tests:** update `tests/test_instruments/test_loader.py`, `test_pool.py`, `tests/test_config/test_station_compliance.py`, `tests/test_matching/`; add: role with `instrument_id` resolves its driver from the catalog entry; role `driver` wins; `catalog_ref` gives the rename error.
- **Run:** `timeout 300 uv run pytest tests/test_instruments tests/test_matching tests/test_config -q`
- **Docs:** regenerate reference docs; `docs/concepts/configuration/stations.md`, `docs/how-to/configuration/configuring-stations.md`, `docs/tutorial/07-real-instruments.md`; skill `testerkit-stations`.
- **STOP if:** making `InstrumentConnected.instrument_id` optional breaks a reader in `data/` — report the reader.

### P7-3 · Assets found by model + serial; role-name join removed — sonnet
- **Goal:** §6c, §6d "Station says where, instrument says who", Y38.
- **Change:**
  - `models/instrument_asset.py` `InstrumentAssetFile`: remove `protocol`, `driver`, `resource`, `catalog_ref`. Keep `id`, `info`, `calibration`.
  - `store.py`: `find_instrument_asset(model, serial, *, project_root) -> InstrumentAssetFile | None` over `list_instrument_assets` (model compared case-insensitively, serial exactly); `detect_file_type` recognises an asset by `info` / `calibration`.
  - `instruments/loader.py` `resolve_station_instruments(station_config)` — drop the `instrument_files` parameter and the `instrument_files.get(role)` join. A role with a pinned `serial` and an `instrument_id` looks its asset up before connect (model from the catalog entry) for the declared entry.
  - `instruments/lifecycle.py` `verify_and_wrap`: after `get_instrument_info(driver)`, look the asset up by the live model + serial and set `record.calibration` from it.
  - Callers: `pytest_plugin/__init__.py` `instrument_records`, `cli/station.py` (`station_validate`, `station_update`, `station_init`), `cli/instrument.py`, `connect.py`, `init.py` (the comment and scaffold that rely on asset id = role).
  - Session-start error: two roles with the same `instrument_id` where either has neither `resource` nor `serial` (‡ `roles 'dmm' and 'dmm2' are both <catalog id> and at least one has no address and no serial; pin a serial or an address on each.`).
- **Not added:** an `options` field on asset records (the design mentions options as a unit fact but gives no shape).
- **Asset records stay optional:** no asset found → calibration empty, no error (the gate is P7-6).
- **Tests:** rewrite `tests/test_instruments/test_loader.py`: no join by role name; asset found by live model + serial; pinned-serial lookup before connect; two-identical-roles error; asset file with `resource:` rejected by `extra="forbid"`.
- **Run:** `timeout 300 uv run pytest tests/test_instruments tests/test_init.py tests/test_connect.py tests/test_plugin_fixtures.py -q`
- **Docs:** `docs/concepts/configuration/stations.md`, `docs/reference/operator-ui/instruments.md`, `docs/how-to/configuration/configuring-stations.md`; regenerate reference docs.
- **STOP if:** the operator UI instrument pages (`ui/pages/instruments/`) edit the removed asset fields — list the fields and stop; UI changes are P10-4.

### P7-4 · Identity mismatch stops the run — sonnet
- **Goal:** §6d "Identity mismatch stops the run, every phase", Y41.
- **Change:** `instruments/lifecycle.py`:
  - `verify_instrument_identity`: remove the `strict` parameter. Compare the
    live model against the catalog entry's `model` (through the role's
    `instrument_id`) and the live serial against the role's pinned `serial`.
    Manufacturer is never compared. Nothing declared → no comparison.
  - a mismatch raises a new `IdentityMismatchError(Exception)`; the
    `instruments` fixture lets it propagate as `pytest.UsageError` (remove the
    `except ValueError: continue` only for this error type).
  - `verify_and_wrap`: emit the existing `IdentityVerified` event every time —
    `expected` = declared model / serial, `actual` = live identity, `matches`,
    `mismatches`; when nothing is declared, `expected={}` and `matches=True`.
- **Error (‡):** `role 'dmm' at USB0::…::A: expected model 34461A (catalog keysight_34461a), found 34465A serial MY555. Fix: connect the right instrument, or change instrument_id on the role in stations/bench-a.yaml.` (serial variant: `expected serial MY123, found MY555`).
- **Reuse:** `InstrumentInfo`, `get_instrument_info`, `IdentityVerified`.
- **Tests:** rewrite the identity cases in `tests/test_instruments/test_lifecycle.py`: model mismatch stops in development and in production; serial pin mismatch stops; manufacturer difference (Agilent vs Keysight) does not; nothing declared passes and emits `IdentityVerified` with empty `expected`; the event is in the event log (`tests/test_data/test_instrument_events.py` pattern).
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_lifecycle.py tests/test_data/test_instrument_events.py -q`
- **Docs:** `docs/how-to/configuration/configuring-stations.md`; regenerate `event-types.md`.
- **STOP if:** mocked instruments would now fail the check — they must stay unchecked (`if not record.mocked`).

### P7-5 · One run instrument entry per role — sonnet — at-rest field name partial (G-ID)
- **Goal:** §6d "Run record entries", Y42, Y43.
- **Change:**
  - `data/events.py` `InstrumentConnected`: add `identity_source: str | None` and `cal_source: str | None`, values `instrument | config | none`.
  - Run-start emitter (`execution/instrument_events.py` `emit_instrument_events`): the declared entry — identity and calibration from catalog → role → asset; sources `config` where a value came from files, `none` where empty.
  - Connect emitter (`instruments/pool.py` `_emit_connected`): the live entry — `identity_source=instrument` when the instrument answered; calibration from the asset found by live serial (`cal_source=config`) or `none`.
  - Projection (`data/backends/_event_accumulator.py` `_build_instrument_records` and `_reserved_instrument_lookups`): one entry per role; each field takes its latest non-empty value across that role's events (not whole-entry replace). Apply the same rule wherever the in-flight path builds instrument rows (`data/live_rows.py`, `data/live_projection.py` — find with `timeout 300 grep -rn "InstrumentConnected\|instrument_records" src/testerkit/data`).
  - At rest: add `identity_source`, `cal_source` to `INSTRUMENT_STRUCT_FIELDS` (`_row_helpers.py`), `_INSTRUMENT_STRUCT` (`schemas.py`) and `instruments_materialized` (`_runs_duckdb_daemon.py`). Requires P7-1 passed.
  - No `asset_id`. No stored `state` field: a run that stops before connect simply keeps the declared entry.
- **Blocked part (G-ID):** the at-rest struct field that carries the catalog id is named `id` today. Until answered, keep the name `id` and store the event's `instrument_id` value in it (what the code already does).
- **Tests:** `tests/test_data/test_instruments_per_step.py` and a new `tests/test_data/test_instrument_entry_cascade.py`: a run with two roles yields exactly two entries (today four); the connect event's empty `cal_due` does not wipe the declared one; a run ended before connect keeps the declared entry with `identity_source=config`; the conventions test for in-flight vs materialized columns stays green.
- **Run:** `timeout 300 uv run pytest tests/test_data/test_instrument_entry_cascade.py tests/test_data/test_instruments_per_step.py tests/test_data/test_instrument_events.py tests/test_conventions.py tests/test_data/test_golden_corpus.py -q`
- **Docs:** regenerate reference docs; `docs/reference/data/parquet-schema.md`, `docs/how-to/execution/traceability.md`.
- **STOP if:** the runs daemon or accumulator needs a behaviour change beyond the projection rule (both are load-bearing; list their behaviours first), or the golden corpus changes for runs that have no instruments.
- **Ask first:** what `identity_source` a mocked role records (the design does not say).

### P7-6 · Calibration gate — sonnet — one condition partial (G-CALREAD)
- **Goal:** §6e, Y44. Needs P5-4 and P7-3.
- **Change:** `models/project.py` `PhasePolicy`: `calibration: Literal["warn", "required"] = "warn"`. New `check_calibration_gate(records, policy)` in `instruments/lifecycle.py`. With `required`: an autouse session fixture in `pytest_plugin/autouse.py` requests `instruments` so every station role connects before step 1; then every non-mocked role (shared multi-site roles included) must have a calibration record that is not past due; otherwise the session stops with one error listing every failing role.
- **Error (‡):** `calibration is required in test_phase 'production' and these roles fail: dmm (no calibration record), psu (due 2026-10-01, 48 days overdue). Fix: add or update the asset records under instruments/, or change phases.production.calibration in testerkit.yaml (a committed change).`
- **No override:** no CLI flag; a profile cannot change it (there is no profile key).
- **`warn`:** today's `check_calibration` warnings, unchanged.
- **Blocked part (G-CALREAD):** "an instrument-reported cal date conflicting with the record" — nothing in the code reads a calibration date from an instrument (`get_instrument_info` returns identity only). Ask how it is read before building that condition.
- **Tests:** `tests/test_instruments/test_calibration_gate.py` — required + missing record stops; required + overdue stops; both roles listed in one error; mocked role exempt; `warn` only warns; development with no policy unchanged; the local-edit workaround is covered by the existing dirty-git demotion test.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_calibration_gate.py tests/test_instruments/test_lifecycle.py tests/test_execution/test_phase_policy.py -q`
- **Docs:** regenerate reference docs; `docs/how-to/configuration/configuring-stations.md`.
- **STOP if:** connecting every role before step 1 changes multi-site orchestration (`execution/site_runner.py`).

### P7-7 · Station designs with `base:`; station types removed — BLOCKED (G-O3, G-ST)
- **Goal:** §6d "Station designs", Y37.
- **When unblocked:** `StationConfig.base: str | None`; `store.load_station` goes through `_load_with_inheritance` with a station merge function at the grain O3 decides; delete `StationType`, `InstrumentConfig`, `validate_station_against_type` (`models/station.py`), `load_station_type` / `save_station_type` (`store.py`), check 1 of `validate_phase_wiring`, the `stations/types/` handling in `_build_run_metadata`, `examples/07-profiles/stations/types/bench.yaml`; a profile names a design the way ST decides; `tests/test_config/test_station_compliance.py` is rewritten.

---

## 13. Phase 8 — Switch protection (design §6f, Y48)

Independent of every other phase. The rule, the two error texts and the test
list come from the research note `.tmp/yaml-sweep/fable-asset-model.md` §3C′ in
the **main checkout** (git-ignored; copy the error texts from the cards below,
which quote it). Tests are written before the code in each card.

Multi-process tests spawn child processes with `multiprocessing` (spawn
context) that take keys through `locks.py`; they use a fake switch driver that
appends each call with a timestamp to a file. They set a unique lock namespace
per test by using unique fake addresses (`f"FAKE::{uuid4().hex}::INSTR"`), not
by moving `TESTERKIT_HOME`.

### P8-1 · Characterize today (tests 1–5) — sonnet
- **Goal:** "5 characterize today".
- **Create:** `tests/test_instruments/test_switch_protection_today.py` with five tests that pass on the current code:
  1. the switch lock is released at each test's teardown, not at session end;
  2. two processes sharing a switch: the second waits and fails with `ResourceInUse` (use a short `lock_timeout`, not 30 s);
  3. two processes calling `close_channels` on one shared switch reach the driver interleaved;
  4. two processes can each close the same channel with no error;
  5. a process killed with a route closed leaves the relay closed and nothing another process acts on.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection_today.py -q`
- **STOP if:** any of the five does not hold today — report what happens instead; the rule was designed against these facts.

### P8-2 · Per-channel ownership and the command gate — sonnet
- **Goal:** §6f bullets 1–3 and 7; tests 6, 7, 8, 13, 14, 16.
- **Change:**
  - `instruments/locks.py`: `ResourceMeta` gains `site: str | None` and `connection: str | None`; add `clear_holder(resource)` (empties the key file), `owned_keys(prefix) -> list[tuple[str, ResourceMeta]]` (key files under the prefix whose lock is held by a live process) and `orphaned_keys(prefix) -> list[tuple[str, ResourceMeta]]` (key files under the prefix that hold details while their lock is free).
  - `instruments/route_manager.py`: `RouteManager.__init__` takes `switch_addresses: dict[str, str]` (role → `resource`, built in the `_route_manager` fixture from `instrument_records`) and the `InstrumentPool`. Replace `_acquire_lock_if_needed`'s role-name key and the in-memory-only `_channel_owners` check:
    - key per channel: `f"{address}#ch#{channel}"`; gate key: `f"{address}#gate"`.
    - `activate`: take the gate; take all of the route's channel keys in sorted order, all or nothing (release what was taken on a conflict); `close_channels`; release the gate. A conflict waits up to `lock_timeout`, then raises `RouteConflictError` with text (a).
    - `deactivate`: take the gate; `open_channels`; `clear_holder` and release each channel key; release the gate.
    - a route may close only while this step holds the routed instrument's reservation: add `InstrumentPool.holds_reservation(role) -> bool` reading its existing `_locks`; otherwise raise `RouteConflictError` (‡ `cannot close route '<connection>': this step does not hold instrument '<role>'.`).
    - a mocked switch takes no keys.
  - Lock order: instrument reservation → gate → channels sorted.
- **Error (a), copy exactly (values filled in):**
  ```
  step 'rails' (site right): cannot close route 'rail_3v3' — switch channel 101 on TCPIP::10.0.0.20::INSTR is owned by
  pid 4812 (station bench_07, site left, connection 'rail_5v0', since 14:02:11Z). Waited 30 s.
  Fix: wait for that step to finish, or wire the two connections to different channels (fixtures/buck_mux.yaml).
  ```
- **Tests:** `tests/test_instruments/test_switch_protection.py` — 6 (B waits then fails with text (a) naming A), 7 (different channels close in parallel from two processes), 8 (driver call log shows no overlapping commands), 13, 14 (two addresses under one role name do not block; one address under two role names does), 16.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection.py tests/test_instruments/test_route_manager.py tests/test_instruments/test_locks.py tests/test_config/test_switch_route.py -q`
- **STOP if:** the switch is served to site workers by the instrument server (`instruments/server.py`, `_TESTERKIT_SHARED_ROLES`) — the research note says how the gate travels through `RemoteInstrumentProxy` "was not designed". Build the local path, prove tests 6–8 with direct processes, and report the served-switch gap.

### P8-3 · Whole-switch use — sonnet
- **Goal:** §6f bullet 4; tests 9, 10.
- **Change:** `instruments/switch.py`: `SwitchGuard`, a wrapper the `instruments` fixture puts around a non-mocked switch driver; it forwards everything and intercepts `open_all`: under the gate, refuse when `owned_keys(address)` (P8-2) shows another process owns a channel on that address — raise `RouteConflictError` with text (b). A step whose test takes the switch's role fixture (the role name is in `item.fixturenames`) takes a whole-switch key `f"{address}#all"` at setup and releases it at teardown; while it is held, `activate` in other processes waits and fails with text (a) naming the holder; taking it fails with text (b) when others own channels.
- **Error (b), copy exactly:**
  ```
  open_all on switch TCPIP::10.0.0.20::INSTR (role 'mux') refused: 2 routes are owned by other processes:
    channel 102 — pid 4812 (station bench_07, site left, connection 'rail_5v0', since 14:02:11Z)
    channel 201 — pid 4815 (station bench_07, site right, connection 'rail_3v3', since 14:02:12Z)
  Fix: run it when those steps have finished. To open only your own routes, no call is needed: they open at step end.
  ```
- **Tests:** 9 (`open_all` refused with text (b) while another process owns a channel; allowed when none does), 10 (role-fixture step blocks others' closes and is blocked by their channels).
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection.py -q -k "open_all or whole_switch"`
- **STOP if:** wrapping the switch breaks `RouteManager._is_switch` or the observer/proxy wrapping in `verify_and_wrap`.

### P8-4 · Teardown and crash recovery — sonnet
- **Goal:** §6f bullets 5, 6; tests 11, 12.
- **Change:** `RouteManager.deactivate_all`: open only this process's own routes with `open_channels`; never `open_all` (already true — keep, and add the test). On `activate`, a channel key that is free but still holds details is orphaned: call `open_channels([channel])` first, `clear_holder`, then proceed. At `RouteManager` construction (session start) do the same for every orphaned channel on each switch address this session uses. Emit the existing `RouteOpened` event for each recovered channel.
- **Tests:** 11 (teardown leaves another process's closed route closed), 12 (kill a child with a route closed: the next acquirer opens it first; a fresh session opens all orphans on that address; the driver log contains no `open_all`).
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection.py -q -k "teardown or orphan"`
- **STOP if:** a killed child's key file is not readable after its lock frees (the research note states the details stay in the file; test 5 in P8-1 checks it).

### P8-5 · Close out — sonnet — test 15 excluded
- **Do:** delete `tests/test_instruments/test_switch_protection_today.py` cases 2–5 (they described behaviour that is now different; case 1 moves into the new file). Update `docs/how-to/execution/multi-uut-testing.md` and `docs/concepts/configuration/fixtures.md` with the rule in user terms and its three stated limits (only `open_all` / role-fixture use is gated; single PC; orphan recovery could open a power-holding relay).
- **Excluded:** test 15 (`switching: step` owns all its channels for the step). `switching: step` belongs to the binding patterns Y49 moved to the test-code pass. Do not write the key or the test.
- **Run:** `timeout 300 uv run pytest tests/test_instruments tests/test_execution/test_multi_uut_e2e.py tests/test_execution/test_site_runner.py -q`

---

## 14. Phase 9 — Run record columns

### P9-1 · `sequence_id` and `profile_id` — sonnet
- **Goal:** §7, Y36.
- **Change:** add both, nullable strings, beside `fixture_id` on the whole run path — the same file list as P6-5 (`RunStarted`, `TestRun`, `_emit_run_start_events`, `execution/metadata.py`, `_row_helpers.py`, `schemas.py`, daemon tables and in-flight twin, `read_models.py`, `RunRow`). Values: `sequence_id` = the active sequence id (P3-4), empty on bare runs; `profile_id` = the resolved profile name (`get_active_profile_name()`, which already covers `default_profile`), empty when none. Remove the `"profile"` key from `build_run_metadata`'s dict in favour of the new field.
- **Tests:** `tests/test_execution/test_run_record_ids.py` — `--sequence buck --test-profile production` records both (read through `RunsQuery`); `default_sequence` / `default_profile` record too; a bare run records neither; old parquet reads back null.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_run_record_ids.py tests/test_conventions.py tests/test_read_models.py tests/test_runs_query tests/test_data/test_golden_corpus.py -q`
- **Docs:** regenerate reference docs; `docs/reference/data/parquet-schema.md`; `docs/how-to/execution/traceability.md`.
- **STOP if:** the cloud contract test (`tests/test_server_contract.py`, `scripts/check-server-compat.sh`) fails — report; the server stores the existing model and is changed separately.

### P9-2 · Latest key includes `sequence_id`; UI groups by sequence — BLOCKED (G-LATEST)
- **Goal:** §3.8, §7, Y29.
- **Why blocked:** no Latest key exists in this repo to extend. The nearest code is the first/last-run partition `(uut_serial_number, part, station, phase)` in `analysis/measurements_query.py`; whether that is "Latest", and which UI page groups by sequence, needs the owner.

---

## 15. Phase 10 — CLI, MCP, HTTP, operator UI

Every MCP tool has an HTTP equivalent (project rule). MCP and HTTP names below
follow the existing patterns because the design names only the CLI commands.

### P10-1 · CLI: `sequences list`, `profiles list`, `profiles show` — sonnet
- **Goal:** §4 "Listing", Y18 C5.
- **Create:** `src/testerkit/cli/sequences_cmd.py` and `src/testerkit/cli/profiles_cmd.py`, registered in `cli/__init__.py` like `station`. Commands, exactly:
  `testerkit sequences list [--test-phase]`,
  `testerkit profiles list [--test-phase] [--sequence]`,
  `testerkit profiles show <name> --sequence <id>`.
- **Behaviour:** `sequences list` — id, step count; with `--test-phase`, only sequences that some profile with that `test_phase` lists. `profiles list` — name, `test_phase`, sequences; filters by phase and by sequence. `profiles show` — the resolved sequence after `apply_profile` (P5-1), one row per step field with its **origin** (`code`, `sequence`, `calling step`, `step`, `profile`), followed by the vector preview line (P3-8) for each step that has sweeps. Each command takes `--json` like `testerkit instrument list`.
- **Service functions:** put the logic in `execution/sequences.py` (`list_sequences_for_phase`, `list_profiles`, `resolved_view(sequence_id, profile_name) -> ResolvedView` model) so MCP and HTTP reuse it.
- **Not printed:** the mode and retry grain per step (§8).
- **Tests:** `tests/test_cli/test_sequences_profiles.py` with `click.testing.CliRunner` against a `tmp_path` project.
- **Run:** `timeout 300 uv run pytest tests/test_cli/test_sequences_profiles.py -q`
- **Docs:** regenerate reference docs (`cli.md`).
- **STOP if:** "origin" cannot be produced without recording it during resolution — then add an origin map to `ResolvedStep` in P3-3/P5-1's module and say so.

### P10-2 · MCP — sonnet
- **Change:** `mcp/tools.py` `_list_entities` / `_get_entity`: add types `sequence` and `profile` (`testerkit_project(action="list"|"get", type=…)`), and `action="resolve"` taking `id=<profile>` and `sequence=<id>` returning `resolved_view(...)`. `schema_tool`: `sequence` and `profile` come from `SCHEMA_MAP` already. Update the tool docstrings in `mcp/server.py`.
- **Tests:** extend the MCP tool tests (find them with `timeout 300 grep -rln "testerkit_tool\|_list_entities" tests`).
- **Run:** the files that grep finds, under `timeout 300 uv run pytest … -q`.
- **STOP if:** `testerkit_project` has no place for a `resolve` action without changing its signature — report the signature.

### P10-3 · HTTP — sonnet
- **Change:** `api/app.py`: `GET /sequences`, `GET /sequences/{sequence_id}`, `GET /profiles`, `GET /profiles/{name}`, `GET /profiles/{name}/resolved?sequence=<id>`, modelled on `/stations` and `/stations/{station_id}`; response models in `api/responses.py`.
- **Tests:** `tests/test_api/test_sequences_profiles_api.py` with FastAPI's `TestClient`.
- **Run:** `timeout 300 uv run pytest tests/test_api -q`
- **Docs:** regenerate reference docs (`api.md`).

### P10-4 · Operator UI — sonnet
- **Change:** `ui/pages/profiles/list.py` and `detail.py`: remove the Extends and Facets columns, `_resolve_extends_chain` and the chain card; show `test_phase`, sequences, fixture, station type; the detail page shows the resolved view for a sequence picked from a dropdown above the content, with the choice mirrored in the URL. `ui/shared/services.py`: the profile row model loses `extends` / `facets`. `ui/pages/instruments/*` and `ui/pages/stations/*`: field renames from P7-2 and P7-3 only.
- **Rules:** `page_layout`, `page_header`, `data_table`, `format_datetime`; a real empty state (‡ "No profiles yet. Add a file under profiles/ — see the profiles guide."); no new sidebar entry (the design names no sequences page).
- **Tests:** no profile tests exist under `tests/test_ui/` today; add `tests/test_ui/test_profiles_service.py` for the row model in `ui/shared/services.py`. Then run the app and check both pages with Playwright (snapshot + console errors).
- **Run:** `timeout 300 uv run pytest tests/test_ui/test_profiles_service.py tests/test_ui/test_ui_surface.py -q`
- **Docs:** `docs/reference/operator-ui/profiles.md`, `docs/how-to/overview/operator-ui-tour.md`, screenshots via `scripts/regenerate-ui-screenshots.py`.
- **STOP if:** the launch page needs a sequence picker to be useful — the design does not ask for one; report it as a gap.

---

## 16. Phase 11 — User docs, examples, skills

Each page: write (docs-writer agent, claims checked against source), audit
(`audit-accuracy`), fix to zero critical, then the next page. Skills are
single-sourced on the shipped docs, so pages come before skills.

### P11-1 · New and rewritten pages — sonnet (docs-writer), one page per run
In this order: `docs/how-to/execution/sequences.md` (new: file, step, params, sweeps, requires, on_fail, roles, sub-sequences, bare runs; simple form first, Y2); `docs/how-to/execution/profiles.md` (rewrite); `docs/how-to/execution/vector-expansion.md` (done in P1-8; add sequence sweeps); `docs/how-to/execution/limits.md`; `docs/how-to/execution/operator-prompts.md`; `docs/how-to/execution/spec-driven-testing.md` (part identity); `docs/how-to/configuration/configuring-stations.md`; `docs/concepts/configuration/index.md`, `stations.md`, `fixtures.md`, `parts.md`; `docs/concepts/execution/step-hierarchy.md`; `docs/tutorial/04-limits.md`, `05-configuration.md`, `09-production.md`; `docs/reference/pytest/markers.md`; `docs/integration/runtime/pytest-existing.md`. Add the new page to the how-to index.
- **Find stale text first:** `timeout 300 grep -rlniE "sidecar|facets|extends:|--part|catalog_ref|stations/types|linspace" docs --include=*.md` excluding `docs/_internal/`.

### P11-2 · Examples — sonnet, YAML edits haiku
- `examples/04-sidecar-markers` → a sequence example: `sequences/<id>.yaml` replaces `tests/test_rail.yaml`; rename the folder only if the owner says so (the README index and docs link to it).
- `examples/06-station-catalog`, `07-profiles`, `12-parallel-sites`: sidecar → sequence; `07-profiles/profiles/*.yaml` to the new shape (`rail_family.yaml` existed only as an `extends` parent — its content moves to the sequence steps); station role keys per P7-2.
- Each example still passes on a clean machine: `timeout 300 uv run pytest examples/<name> -q` for every changed example.
- Update `examples/README.md` and each example's `README.md`.

### P11-3 · Generated reference and drift check — haiku
- `timeout 300 uv run python scripts/generate_reference_docs.py --all`
- `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py tests/test_schemas.py -q`
- Commit in the foreground so the `reference-docs-drift` hook runs.

### P11-4 · Skills — sonnet
- `src/testerkit/skills/testerkit-profiles/SKILL.md` (uses `--part` as a facet today), `testerkit-tests`, `testerkit-stations`, `testerkit-parts`, `testerkit-sites`, `testerkit-mocks`, `templates/project-instructions.md`, `README.md`: point at the updated pages; remove sidecar, facet, `extends`, `--part`, `catalog_ref` usage. The MCP prompt text in `mcp/server.py` gets the same pass.
- **Run:** `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- Then one `docs-reader` pass over the rendered docs; fix what it finds page by page.

---

## 17. Phase 12 — Retirements

### P12-1 · Sidecars retire — BLOCKED (G-O11)
- **Goal:** §3.9, Y15.
- **Why blocked:** `testerkit init` scaffolds a test plus a sidecar (`src/testerkit/init.py`, the Tier 0/1 scaffold writing `tests/test_smoke.yaml`). What it writes instead is open row O11.
- **When unblocked:** delete `execution/sidecar.py`'s `load_sidecar`, `merged_test_entry`, `_merge_*` helpers (move `resolve_limit` / `_resolve_single` to `execution/limits.py` unchanged); delete `execution/cascade.py`; `SidecarConfig`, `TestEntry.tests` and `TestEntry.runner` if nothing else uses them; the sidecar branches of `_cascade_for_item` and `_cascade_parametrize_for_metafunc`; `"sidecar"` in `schema_export.py`; convert the test files that use sidecars (30 files mention them: `timeout 300 grep -rlni sidecar tests`) to one-step sequences; `tests/test_execution/test_markers_sidecar.py` becomes sequence tests. No migration tool (no users).

### P12-2 · Dead-code sweep — sonnet
- After phases 3–10: `timeout 300 grep -rnE "facets|extends|station_type_template|test_node_aliases|test_node_configs|prompt_for_serial|profile_facets" src tests` — everything left is either removed or reported. Run the `design-review` skill on `src/testerkit/execution/` and `src/testerkit/pytest_plugin/` and hand its findings to the owner; fix nothing it finds without a decision.

### P12-3 · `mock_instruments` leaves `testerkit.yaml` — BLOCKED (G-A4)
- **Goal:** §6 ("becomes a run mode (CLI flag or `pytest.ini`)").
- **When unblocked:** remove `ProjectConfig.mock_instruments`; `mocks_active` (`pytest_plugin/helpers.py`) drops step 3 of its resolution; 21 files under `examples/` mention it and `init.py` writes it — each `testerkit.yaml` that sets it moves to `addopts = --mock-instruments` in its `pytest.ini`.

### P12-4 · Final gate — haiku
Run, each under `timeout 300`, and report every failure without fixing:
- `uv run ruff check .` and `uv run ruff format --check .`
- `uv run pyright`
- `uv run python scripts/generate_reference_docs.py --all` followed by `git status --short docs/reference` (must be clean)
- the suite in chunks: `uv run pytest tests/test_config tests/test_instruments -q`; `uv run pytest tests/test_execution -q -x` (split by `-k` halves if it exceeds the limit); `uv run pytest tests/test_data -q`; then the remaining top-level `tests/test_*` folders and files in groups that fit.
- every example: `uv run pytest examples/<name> -q`.

---

## 18. Review checklist (coordinator, after every phase)

Read every diff. A "no" on any line sends the card back.

1. **Plan adherence.** Does the diff contain only what its card lists? No extra YAML keys, flags, env vars, model fields, events, columns, CLI commands, fixtures or helper abstractions. Every deviation is escalated to the owner before anything else.
2. **Names.** Every user-visible name appears in `config-design.md`. Each ‡ error text was shown to the owner.
3. **Scope.** Nothing from design §8 or §9 crept in. Gated parts are still rejected or untouched, exactly as the card says.
4. **No test-code API change (Y49)** beyond the three listed in section 1: no new markers besides `testerkit_params`, no new fixtures for tests, `context.connections`, `pins`, `routes`, `fixture_manager` untouched.
5. **Reuse.** The card's "Reuse" items were used; no second copy of generator expansion, comparator logic, marker application, the class-container mechanism, lock files, or the `fixture_id` column path.
6. **Pydantic and the store.** New shapes are models; no raw dicts across function boundaries; no `yaml.safe_load` / `yaml.dump` outside `store.py`; new file kinds are registered in `FILE_LOADERS`, `detect_file_type`, `SCHEMA_MAP`, `GLOB_MAP`.
7. **Errors.** Each new failure names file, field and fix (`ConfigError`); nothing that the design says is an error only warns, and the named warnings (unbound param, synonym, near-synonym, uncovered range outside production) only warn.
8. **Tests target the change.** Each behaviour in the card has a test that fails without the change. No `tmp_path` daemon, no `--data-dir` to pytester, unique identifiers, no flaky or skip markers, `tests/test_conventions.py` green.
9. **Data.** New columns and struct fields are additive and nullable; old files read back null; events stay the source and the projection is derived; in-flight and materialized columns match.
10. **Docs.** The card's pages are updated and audited one at a time; generated reference docs regenerated, not hand-edited; examples run; skills point at the pages.
11. **Hygiene.** `ruff`, `pyright` clean; top-level imports; no comments narrating removals; no compatibility aliases; commit made in the foreground with hooks.
12. **One independent check.** Before telling the owner a phase is done, a separate reviewer agent (not the builder) re-runs the card's commands and reads the diff against the card.

---

## 19. Not planned, and why

| Design item | Reason |
|---|---|
| §5.5 wiring `expr`, `lookup`, `steps` | `steps` uses `below:` (O15); the design gives no evaluation rule for `expr`. Needs an owner spec. |
| §5.2 bands, §5.3 units | Cards P2-3, P2-4 exist but are blocked (O7, O14). |
| §5.3 synonym autofix and CI-error mode; pint | O7. |
| §5.4 net driver-contention check | O7. |
| §3.3 / §3.7 a YAML step calling a class | O7. |
| §3.6 `gate:` | O8 (card P4-3 blocked). |
| §3.8 "a missing sequence may become an error in production" | Conditional ("if operators misuse it"); not a decision. |
| `testerkit match` CLI | §6 states it is not built; it does not say to build it. |
| `testerkit init` writing a sequence | O11. |
| A launch-page sequence picker; a sequences UI page | Not in the design. |
| `options` on asset records | Mentioned, no shape given. |
| Inline `profiles:` in `testerkit.yaml` | The design says profiles are files; it does not say the inline form goes. Left as is. |
| Catalog files outside this worktree (the design's "~309 lists", "102 names") | Not in this worktree; migration is O5 (E4). |
| Fixture `instrument:` → `role:`, sites stating only differences, wiring-check step, folder layout | AD14, AD15, AD16, AD22. |

## 20. What was not verified

- **Pytest behaviour in Phase 0** — that `pytest.Function.from_parent(..., callobj=…)` under a custom `pytest.File` gets fixtures injected, and that `pytest_pycollect_makeitem` can substitute a wrapped callable, is from memory of pytest's public API. Proving it is the purpose of Phase 0.
- **Whether deselected items can be re-added** for `requires` (P4-1) with public API.
- **`config.invocation_params`** exposing "no test paths were given" (P3-4).
- **Line numbers** are not cited; functions are named instead. Every named module, class and function was found by reading or grep on 2026-11-18, except: the exact set of `.range.min/.max` readers (P2-1 gives the grep), the in-flight instrument row builders (P7-5 gives the grep), the MCP tool tests' location (P10-2 gives the grep), and the names of tests inside `tests/test_ui/`.
- **Switch tests 1–5** describe today's behaviour from reading source; none was run (the research note says the same).
- **The research note** `.tmp/yaml-sweep/fable-asset-model.md` lives in the main checkout, is git-ignored and may disappear; the two error texts and the 16-test list are copied into Phase 8 for that reason.
- **Card time and size** were not estimated.
- **The cloud server** (`testerkit-server`) was not read; P9-1 and P6-5 add run columns it will eventually store.

## 21. Progress log

| Date | Card | Who | Result |
|---|---|---|---|
| 2026-11-18 | — | planner | Plan drafted; awaiting owner approval and gate answers. |
