# TesterKit configuration — final design

**This page is the single current statement of the config redesign.** It is
built from the decision log `sequences-and-yaml.md` (rows Y1–Y137; later rows
win where they say amends / replaces / retires). That log is history. The
companion `config-before-after.md` has the full rename table and before/after
examples; this page cross-references it instead of repeating them.

Every claim cites a row, like (Y96). Nothing below is built yet. The code still
has sidecars, facets, profile `extends`, `catalog/`, role-name joins and
numpy-named generators.

**Scope of this pass (Y49):** YAML/config, data records and engine behaviour.
Test code keeps today's API; its simplification is a later pass (§9).

**Status:** all owner decisions are made (Y86, Y112, Y117–Y137). There are no
open owner decisions. What remains is build-time checking (§10). The
"Conflicts found" list (§12) is fully resolved; no conflicts remain.

---

## 1. One page

### 1.1 Vocabulary

| Word | Means | Row |
|---|---|---|
| role | a test's named need ("dmm_in"); the abstraction tests code against | Y60, Y46 |
| type | a category only (`dmm`, `smu`; pin `signal`/`ground`) | Y56, Y60, Y114 |
| definition | the exact model/design file: instrument, fixture, station, part | Y60, Y64 |
| asset | one physical copy of an instrument, fixture or station | Y59, Y60 |
| family | a definition others build on with `base:` (prose word only, no key) | Y56, Y69 |
| `name` | what a person wrote: step name, dict key | Y76, Y80, Y103 |
| `_id` | one thing, never a label: generated, assigned outside, or a config file name (`sequence_id`, `profile_id`) | Y80 |
| params / inputs / conditions | what a step gives a test / what the run records / spec side only (`when:`) | Y53 |
| sweeps / vectors | the loop definition / the expanded rows | Y3 |

### 1.2 File kinds (by folder, never by suffix, Y10)

| Folder | Holds | Row |
|---|---|---|
| `tests/*.py` | HOW to measure; markers are code defaults | Y15 |
| `sequences/<id>.yaml` | WHAT runs, in order: steps (`test` / `sequence` / `prompt`) | Y14, Y75 |
| `profiles/<name>.yaml` | WHICH RUN: phase, fixture, stations, overrides | Y16, Y18 |
| `parts/<id>.yaml` | the product's numbers: characteristics, bands, pins (definition; a unit is never a file) | Y64 |
| `instruments/<id>.yaml` | instrument definitions (was `catalog/`) | Y59 |
| `fixtures/<id>.yaml` | fixture definitions: wiring per pin and site | Y59, Y69 |
| `stations/<id>.yaml` | station definitions: roles and defaults | Y37, Y63 |
| `assets/<any>.yaml` | one physical copy of an instrument, fixture or station | Y59, Y65 |
| `testerkit.yaml` | project defaults, phase policy, dimensions, units | §6 |
| `.testerkit/` | tool state, git-ignored (`recent:`); never changes a verdict | Y33, Y62 |

Subfolders inside a kind folder are free; file name = id, unique per kind
(Y59, Y64). Shipped definitions live in `testerkit/instruments/` beside the
code (Y116).

### 1.3 Selection — "only one" for hardware, never for instructions (Y96)

Order per kind: explicit flag → what the hardware says → `default_<kind>` →
the only one that exists → stop.

| Kind | Order |
|---|---|
| Part | `--uut-part-number` → unit-reported → (no default) → only part file (Y31) |
| Station | `--station` / `--station-serial` → hostname match → `default_station` → only station definition → error |
| Fixture | `--fixture` → profile `fixture:` → `default_fixture` → no step needs one: none → only fitting definition → several: ask (UI) or error (development) → none: error |
| Sequence | `--sequence` → the profile's `sequence:` → `default_sequence` → no sequence (plain pytest run); never auto. `--sequence X` with a profile bound to another sequence = error naming both (Y119, Y118); `--no-sequence` with a profile bound to a sequence = error naming the profile (Y125) |
| Profile | `--test-profile` → `default_profile` → never auto; profiles present but none selected = run with no profile + a tip line, not an error (Y132) |

Every choice is announced in one session line naming what and why, e.g.
`sequence buck (from profile buck_characterization)` (Y119). Adding a
second file never changes the answer silently: the command becomes an error
listing the files (Y96). Off switches: `--no-test-profile`, `--no-sequence`
(Y97). A scan never selects a fixture definition (Y67).

**`--sequence` with test paths, `-k` or `-m` narrows the sequence (Y137).**
`pytest --sequence buck tests/test_rail.py` runs only buck's steps whose
`test:` is in the given paths, plus every step they `requires:` (Y8); `-k` and
`-m` narrow the same way. The sequence still decides order, params, limits
and which steps exist; narrowing can only remove steps. Steps not run are
recorded as not selected, and the session line says
`sequence buck, narrowed by tests/test_rail.py`. Phase rules are unchanged.
Paths and `-k` narrow a run in pytest and never redefine it.

### 1.4 The mapping chain

```
step -> characteristic (part) -> pin -> connection (fixture)
     -> instrument_role (station / fixture `instruments:`) -> definition -> driver
asset = found at connect by definition + serial (§7.5)
```

### 1.5 Override order — later wins, keyed maps replace whole entries (Y79)

```
code default < sequence default < calling step < step < profile < command line
```

The command-line tier is the run-level flags only: `--sequence`,
`--test-profile`, `--fixture`, `--station`/`--station-serial`,
`--mock-instruments`, `--auto-confirm`, `--uut-*`. No flag overrides step fields
(limits, params) (Y117).

Exceptions, stated once (Y79, Y82): innermost spec band wins (Y34); `base:`
merge (Y78); asset overlay of per-asset fields (Y59, Y64); a fixture site's
connection entry overrides only the fields it names (Y122). Part files are never
patched by sequences or profiles (Y15, Y21). Profile top-level `params:` sets a
sequence's defaults, the lowest tier (Y74, Y94, §4).

### 1.6 Reference forms

| Form | Meaning | Row |
|---|---|---|
| `characteristic: rail_3v3` | limit numbers come from the part | Y77 |
| `{param: name}` | a value from the sequence's declared params | Y21, Y55 |
| `{output: step_name}` | an earlier prompt answer; implies `requires:` | Y75 |
| `{linear: {start, stop, count\|step}}` | generators; also `logarithmic`, `repeat`; YAML now, Python helpers deferred | Y11, Y117 |
| `uut_pin`, `fixture_connection`, `instrument_role`, `switch_role` | entry kind with owner in front | Y80, Y60 |

```yaml
# sequences/buck.yaml
params: {vin: 5.0}                       # the interface (Y54)
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {vin: {param: vin}}
    sweeps:
      - load: {linear: {start: 0, stop: 1, count: 3}}
    limits: {v_rail: {characteristic: rail_3v3}}
# run:  pytest --sequence buck --test-profile production
```

---

## 2. Principles (apply to every section)

| ID | Principle |
|---|---|
| P1 | Every key works or is rejected; every mistake fails with file, field and the fix (Y71: old keys fail at load with did-you-mean). Warnings: unbound param (§3.4), instrument-type synonym (Y60, Y25; condition-name synonyms and near-names dropped, Y168), uncovered range in matching outside production (§5.2). Recorded, not warned: unchecked identity (§7.6). |
| P2 | Nothing typed twice (Y50: no demotion-reason field, derivable from `git_commit` + `instruments[].mocked`). |
| P3 | One vocabulary, matching data model and UI (Y60, Y80). |
| P4 | Simple first; complexity is opt-in (Y2). |
| P5 | **Code ⇔ config parity:** anything a marker expresses, YAML expresses the same way — same names, arguments, meaning (Y11, Y13). |
| P6 | Behaviour-changing information lives in file content; a filename or folder carries only what fails loudly when wrong (Y10). |
| P7 | Specs and generators are keys and values only — no string grammars; generator arguments always named (Y22, Y11). |
| P8 | Nothing flows by name between independently written tests; a test argument gets a value only from its own step (Y21). Station roles are the one named alias (Y46). |
| P9 | No automatic uncertainty, TUR or range logic; matching is opt-in (Y28). |
| P10 | Plural key = map keyed by name (`limits`, `prompts`, `params`, `sweeps`); singular = one value (`prompt`, `test`, `sequence`, `limit`). List when position means something; dict when items are named (Y75, Y89). |
| P11 | The dict key is the name, written once: no `name:` inside a dict entry (load error); lists keep `name:` (Y103). |
| P12 | Duplicate map keys in any YAML are a load error naming file, line, key (Y88). |

### What "simpler" means here (owner, 2026-11-16)

Judge every change by these five, not by counting features:

1. **Flat over nested** — read top to bottom.
2. **Consolidated terminology** — one word per idea (`low`/`high`, `count`, one bound shape).
3. **Fewer lines** — measured on real files under the settled design.
4. **More readable** — measured by reading/writing tests, not asserted.
5. **Reused concepts** — one mechanism serves many places (`params`, `sweeps`, `{param:}`, the bound shape, the band list, the definition/asset pattern).

**Implementation complexity is not a cost here** (owner, 2026-11-16). A
capability is judged by the user's path: the simple problem stays simple, each
harder problem gets an opt-in addition that reuses existing concepts.

---

## 3. Sequences

**3.1 File.** `sequences/<id>.yaml`, run with `pytest --sequence <id>`. Not a
pytest module, never generated at run time. Gated on the prototype (§10).
(Y14)

**3.2 Step.** `steps:` (Y51) is a list of `- name:` items; order is run order
(Y89). A step is exactly one of (Y75):

| Step type | Key | Run column `step_type` |
|---|---|---|
| test | `test:` pytest node id (`package.module::name` for an installed library, unproven) | `test` |
| call | `sequence:` another sequence | `sequence` |
| prompt | `prompt:` operator dialog | `prompt` |

A test step (a call step carries only `params`, `sweeps` and call-own fields,
not the marker fields below — Y161) carries today's marker fields — `limits`, `params`,
`sweeps`, `mocks`, `retry`, `prompts`, `characteristics`, `connections` — plus
`requires`, `on_fail`, `roles`, `description`, `auto_answers`, `marks` (Y12,
Y13, Y46, Y49, Y110, Y112, Y128–Y131). `marks:` is a list of single-key plugin
marks (e.g. `[{timeout: 600}]`); a TesterKit mark or `parametrize` = load error;
reference "escape hatch" only (Y128, Y129, Y130). Config marks are prepended, so
for single-valued marks (`timeout`, `flaky`) they beat the code's decorators;
accumulating marks (`usefixtures`, `filterwarnings`) add up; config vs config:
the list replaces whole across sequence default → step → profile (Y131, Y78,
Y79). `profile show` (Y136) and the step's run-report entry list the effective marks
per test (Y131). Wiring keys stay as today (Y49).

**3.3 Names.** `name:` is identifier-style, unique per level (a sequence's
top-level steps, or one group's children), no `/` (Y76, Y88, Y89). `description:`
is optional readable text, shown in the local UI and reports, never referenced,
no run column (Y110). `requires:` and `{output:}` use plain local names,
resolved at the step's own level then outward, never into another group's
children (Y88). Paths exist only in data (`step_path`) and as profile keys
(Y88, Y89).

**3.4 Params and references.** (Y13, Y21, Y54, Y55)
- `params:` at step, call or sequence level; marker `testerkit_params(...)`.
- A sequence's top-level `params:` is its interface (names + defaults, type
  inferred from the default). Callers, profiles and its own sweeps may use only
  declared names; others are a load error listing the declared names. A step's
  or call's `params:` assigns values. `testerkit sequence list` (Y136) shows the
  interface, e.g. `buck(temp=25, vin=5.0)` (Y54).
- A test argument gets a value only from its own step: a constant or
  `{param: name}`. No source and no code default = load error; an unbound
  declared param or loop value = warning (Y21).
- Same name in `params` and `sweeps` at one level = error; unknown name = error
  listing accepted names (Y13).
- `{param: name}` has one form for five uses: test argument, sub-sequence
  argument, list element, whole list, generator argument
  (`{linear: {start: {param: vmin}, stop: {param: vmax}, step: 0.1}}`).
  References resolve before generators expand; results are type-checked; the
  vector preview shows the expanded list. Never allowed in limits (Y21, Y55).
- Sweep and loop values are recorded as `inputs` (Y53).
- Prototype item: overriding a test argument that has a code default needs a
  supported pytest route (§10).

**3.5 Sweeps.** (Y3, Y6, Y11, Y12, Y47)
- `sweeps:` is a list of layers. Keys in one layer step together (equal
  lengths; mismatch = error naming both); separate layers multiply, outer to
  inner (Y6).
- Allowed on a test step, a call, a whole sequence; on a call, keys must be
  the called sequence's declared params (Y12, Y21). A prompt step may take
  `sweeps:` too (Y75).
- Retry applies per pass (Y12).
- Values: a list, a generator, or `{param:}`. Generators in YAML, arguments
  always named (Y11). Python helpers (`linear()` etc. in test code) belong to the
  match the YAML exactly; one small card with the L9 cleanup (Y165, which
  un-defers Y117):
  - `linear(start, stop, step=… | count=…)` — exactly one of step/count; both
    ends included; `count` ≥ 2 is the total; `step` is a positive size; a step
    that doesn't land on stop = load error.
  - `logarithmic(start, stop, count=…)` — real values, both > 0, both ends.
  - `repeat(value, count)`.
  - Arithmetic uses typed decimals. `linspace`/`arange`/`logspace`/`geomspace`/
    `range`, positional-list form and `"start:stop:step"` strings are removed;
    old names error with the replacement. Plain lists (numpy inline) stay valid.
- References and generators resolve first; then the equal-length check and a
  vector-count preview (`vin(3) × load(2) = 6 vectors, outer: vin`) (Y21).
- **Who walks the vectors** (existing behaviour, Y47): a test that takes
  `vectors` runs once and walks them; otherwise pytest makes one item per
  vector. No `loop:` key.

**3.6 Sequence-wide defaults.** A sequence's top level accepts the marker
fields a step does — `limits`, `retry`, `prompts`, `mocks`, `marks`, plus
`params`, `sweeps` — as defaults for its test steps. Keyed maps merge by key;
a step's `v_rail` replaces the sequence's whole. A call step does not carry
these fields (Y161 replaces the "calling step" tier). The
caller's own sequence-level defaults do not flow into the callee. Prompt steps
keep their own singular `limit:`. (Y111, Y129, Y130, Y78, Y79)

**3.7 Flow control.** (Y8, Y19, Y20, Y75)
- `requires: [names]` — running X also runs what X requires, transitively, in
  sequence order, in this run; may name a call step, which must pass whole.
  A requirement is met only by PASSED or DONE; a skipped, failed or errored
  requirement → X SKIPPED with a message naming it and how it ended (Y162).
  Requiring a later step, a
  cycle, or a profile-skipped step = load error.
- `on_fail: continue` (default for every step type) | `stop`, at sequence, step
  or profile by step path (Y118). `stop` = pytest `-x` semantics, after retries; inside a
  loop or call it ends the run unless the calling step says `continue`
  (a calling step's default is `propagate`, Y158).
- `gate:` is retired: an operator prompt is a `prompt:` step (Y75).

**3.8 Prompt steps and dialogs.** (Y75, Y112, Y113)
- One dialog shape (`PromptConfig`): `message`, `prompt_type` =
  `confirm | choice | text | number`, `choices`, `unit`, `timeout_seconds`,
  `limit`. A one-line string = confirm. Two placements: a `prompt:` step (the
  sequence asks) and the test's `prompts:` map (the test asks via
  `prompt("key")`).
- One judging mechanism: singular `limit:` inside the prompt, same shape as one
  `limits:` entry. Text answers use `EQ`/`NE` with a text `nominal`, checked
  against `choices`. A `limit:` in a `prompts:` entry plus the same name in the
  test's `limits:` = load error.
- Outcomes: no limit → DONE; meets → PASSED; misses → FAILED (default
  `on_fail: continue`; steps that `requires:` it are SKIPPED); operator
  Stop/cancel/timeout → TERMINATED, cleanup runs.
- Recorded: every answer as a typed output; a judged number also as a
  measurement named by the step name (or the `prompts:` key); text answers are
  not measurements.
- A prompt step with its own `sweeps:` cannot be referenced by `{output:}`
  (use a looped sub-sequence). Message placeholders are bare `{name}` from the
  step's own params only; unknown placeholder = load error.
- Keys a prompt step accepts: `name`, `prompt`, `params`, `sweeps`, `requires`,
  `on_fail`, `description`, `auto_answer`; anything else = load error (Y113).
- Multi-site: each site's run asks, titled with the site.
- Bare yes/no in YAML 1.1 reads as booleans — choices need quoting.

```yaml
- {name: lid, prompt: "Close the lid"}
- name: lux
  prompt: {message: "Read lux", prompt_type: number, unit: lx, limit: {low: 90, high: 110}}
  auto_answer: 100
```

**3.9 CI stand-in answers.** (Y75, Y112)
- Prompt step: `auto_answer: <value>`. Test step: `auto_answers: {<prompt name>: <value>}`.
  Usable as sequence defaults; a profile overrides them by step name/path as
  plain values. Code form: `testerkit_auto_answers(...)`.
- Switch `auto_confirm:` in profiles; order `--auto-confirm` →
  `TESTERKIT_AUTO_CONFIRM` → profile. Off = stand-ins ignored, operator asked.
- Value may be `{param: name}` from the step's own params. A plain value
  applies to every vector and site.
- Auto-confirm only presses Continue on confirms; other prompts without a
  stand-in = error naming the step; stand-ins are judged; any run with an
  automatic answer is stamped `development`.
- Load checks: an `auto_answers:` key naming no prompt in the step = error; a
  choice answer must be in `choices`.

**3.10 Classes are sequences written in code.** Class ⇔ sequence, method ⇔
step (name = method name), class markers ⇔ sequence fields. A class can't hold
two instances of one method — use YAML. Classes keep pytest's by-name argument
behaviour (one author). A YAML step calling a class is deferred (Y86); bare
pytest shows a class as a group row (Y76). (Y13, Y21)

**3.11 Sub-sequences.** A call step passes `params:` and optional `sweeps:`;
data shows a group row with steps under it. Callers never reach inside a called
sequence; only profiles can (§4). A caller sets only what the callee declares
in its `params:` (and role names, Y156); call-site limits come from part
characteristics or `{param:}` in the callee's limit bounds (Y161). Built after the prototype. (Y21, Y88, Y89)

**3.12 Bare pytest / IDE runs.** (Y21, Y29, Y30)
- A sequence applies with `--sequence`, a profile's `sequence:` (Y119), or with
  no test paths and `default_sequence`. Otherwise code defaults, always; never an
  automatic step pick.
- One friendly line per pytest session, at start, never per test, in every
  project — a tip, not a warning: `Running without a sequence.` and, when
  sequences exist, `Running without a sequence. Available: <ids> — use pytest --sequence <name>`.
- Bare runs **count toward Latest** with empty `sequence_id` (§8.5).

**3.13 Sidecars retire.** YAML limits for one test without a sequence = a
one-step sequence. No sidecar migration (no users). (Y15)

---

## 4. Profiles

- **Files** `profiles/<name>.yaml`, flat; the name is only a name. Facets and
  profile `extends` are gone. (Y7, Y16, Y17)
- **Keys:**

| Key | Meaning | Row |
|---|---|---|
| `test_phase` | the run's phase | Y35 |
| `sequence:` | one sequence (singular); selects it (§1.3); required for `params:` and for `steps:` keyed to a sequence | Y118, Y119 |
| `params:` | sets that sequence interface's defaults (lowest tier); a call site's value or a sweep over that param still wins; undeclared name = load error; needs `sequence:` | Y74, Y94, Y118 |
| `steps:` | dict of overrides keyed by `step_path`, see below | Y118, Y95 |
| `fixture:` | selects the fixture definition | Y16, Y67 |
| `stations: [...]` | station definitions the profile may run on (a `base:` child counts); a check at run start, not a selector; omitted = any | Y90 |
| `mock_instruments:` | whole-run mock switch | Y73 |
| `auto_confirm:` | CI switch (§3.9) | Y112 |
| `on_fail:` | default | Y18 |
| `description:` | optional readable text (internal) | Y110 |

No `runner:` and no `addopts:` in a profile (Y129, Y130). A profile containing
`addopts:` = load error naming where the option goes: `pytest.ini` /
`pyproject.toml` for project-wide options, the command line for per-run options
(CI `--junitxml`, `-n`, `-x`, `-m`) (Y130). The only pytest-related TesterKit key
is step / sequence-default `marks:` (§3.2); nothing pytest-related in
`testerkit.yaml` (Y130).

- **One profile, one sequence** (Y118). A profile names at most one
  `sequence:`. Running it against a different sequence = error naming both.
  Repeating run settings across profiles is accepted. Changing a called
  sequence's step everywhere it runs is done in that sequence (defaults/params,
  Y111, Y54), not in a profile (Y118).
- **Profile `steps:` (with `sequence:`)** is a dict whose every key is a
  `step_path` in that sequence: a bare name = one-segment path from its top;
  `call/child` reaches inside a call; same string as data `step_path`. Each key
  means exactly one step. Each entry replaces whole (Y79); a path entry must
  restate what it keeps (Y94). No nested `steps:`; the path string is the only
  spelling for depth (Y95). Unresolved key = load error; `profile show` lists
  what each key matched (Y118, Y94). Y88's cross-sequence error and Y89's
  name-vs-path meanings no longer exist (Y118).
- **A profile without `sequence:`** carries run settings (`test_phase`,
  `stations`, `fixture`, `mock_instruments`, `auto_confirm`,
  `description`) and works with any sequence; it selects nothing (Y118, Y119).
  `params:` there = load error (Y118). It may have `steps:` for discovered
  tests: keys are the plain run's step paths (test name, `Class/method`, Y76) or
  a pytest node id (`tests/psu/test_rail.py::test_rail`); a name matching more
  than one collected test = load error naming the node ids to use; a key
  matching nothing = load error, except a test excluded by the run's selection,
  which is simply unmatched and `profile show` lists (Y120, Y94). Its step
  settings for discovered tests stay; "a sequence-less profile may bundle pytest
  selection" is dropped (Y130).
- **Selection** — a profile never carries pytest selection (Y130). A named,
  repeatable selection is a sequence; an ad hoc one is `pytest -m` / `-k` / paths
  on the command line (Y130, Y18).
- A profile is the only place that may reach inside a called sequence (Y89,
  Y118).
- **May:** change any step field; `skip: true` (SKIPPED with reason); override
  `on_fail`; override a prompt's whole `prompt:` (Y79, Y113). **May not:** add
  or reorder steps; skip a required step. Every target must exist. (Y18, Y113)
- `limits:`/`params:`/`prompts:` entries merge by key: a named entry replaces
  whole, unnamed untouched, `name: null` removes (a removed limit = measurement
  recorded, not judged, DONE) (Y79).
- **No profile selected (Y132):** profiles present but none selected (no
  `--test-profile`, no `default_profile`) → the run uses flags and `testerkit.yaml`
  defaults only, with one session line `testerkit: no profile (available:
  production, characterization — use --test-profile <name>)` (same pattern as the
  no-sequence tip, §3.12); no profile files → no tip. This replaces today's error.
  `default_profile` still applies; `--no-test-profile` skips it (Y97). Facet flags
  are retired with facets (Y17); profiles are picked only by `--test-profile` or
  `default_profile`. A profile is never required; an instruction is never
  auto-picked (Y96).
- **Phase of a run:** profile `test_phase:` → else `--test-phase` /
  `TESTERKIT_TEST_PHASE` → else `development`; profile + a different flag =
  error; demotion to `development` (dirty git, mocks, automatic answers) stays,
  with no reason field (Y18 C6, Y50, Y75); the phase's requirements follow the
  stamped phase (Y124). Profiles pick the phase, never change its requirement
  list (Y124). `test_phase` is the name everywhere
  (bare `phase` would collide with `MeasurementFunction.PHASE`) (Y35).
- **Listing:** `testerkit sequence list` / `show <name>` (sequences carry no
  phase, Y18), `testerkit profile list [--test-phase] [--sequence]` (the
  command list is written in the execution plan, Y117; every kind has one
  singular group with verbs as subcommands, Y136 — see §7.9),
  `testerkit profile show <name>` (resolved values with origin; no `--sequence`: a bound profile names its sequence, a sequence-less one shows plain-run matches and unmatched keys, Y125),
  with MCP tools and HTTP routes (Y18).

```yaml
# profiles/production.yaml  (illustrative)
test_phase: production
sequence: buck
fixture: buck_3v3_bench
stations: [bench]
params: {vin: 12.0}
steps:
  lid: {skip: true}
  temp_points/rail: {limits: {v_rail: null}}
```

```yaml
# profiles/bench_quick.yaml  (no sequence: settings for discovered tests)
test_phase: development
steps:   # Y120; pytest selection stays on the command line (Y130)
  tests/psu/test_rail.py::test_rail: {limits: {v_rail: {low: 3.0, high: 3.6}}}
```

See `config-before-after.md` §3.9 for full profile examples.

---

## 5. Specs, limits and bands

**5.1 Bound shape.** (Y22, Y24)
- Keys and numbers only. One shape for limits, `when:` conditions and
  instrument ranges: `{low, high, comparator, unit}`; `comparator` = the
  existing ATML/IEEE 1671 `Comparator` codes, default `GELE`; a one-sided code
  takes only its own bound (wrong side = error — today `{low: 5, comparator: LT}`
  passes every value). `min`/`max`/`above`/`below` give a did-you-mean error.
- Tolerance shape `{nominal, tolerance_pct | tolerance_abs}`.
- Tool output words each role: "limit 3.20 ≤ x ≤ 3.45 V", "applies when…",
  "range 1 mV to 750 V". Data columns `limit_low`/`limit_high`/`limit_comparator`.

**5.2 Guardband and limit forms.** (Y81, Y82)
- Guardband is per limit: `guardband_pct` on the limit. The phase-level
  `guardband_pct`, `tur_min` and `--guardband` are removed; phase differences
  come from profiles overriding specific limits by key (Y79).
- `lookup` and `steps` forms are retired (declared, never wired); bands express
  both. `expr` is deferred (ROADMAP Later). `callable` stays (Y81, amends Y2).

**5.3 Bands — covered subsets, no order.** (Y22, Y34)
```yaml
accuracy:
  pct_reading: 0.5                      # optional fallback
  bands:                                # order does not matter
    - {when: {frequency: {low: 1e6, high: 3e9, unit: Hz}}, pct_reading: 0.6}
    - {when: {frequency: {low: 1e8, high: 1e9, unit: Hz}, attenuator: mech}, pct_reading: 0.3}
```
- Each row is a box in condition space: a range = interval with comparator
  edges, a value or list = finite set, an unmentioned dimension = whole axis.
- Overlapping rows must be nested; the row inside another wins. A partial
  overlap, or identical rows, = load error naming the region and fixes. Checked
  pairwise at load, exactly (standard units, decimals).
- Top-level values are the fallback; a row states only differing fields. Tools
  can print each row's effective region. Dense lists: one keyed row per line;
  no positional tables.
- Every `when:` value is a bound, a single value or a list (any-of). Every
  `when:` name used anywhere in the list needs a value source; units checked.
- Gaps allowed; a planned vector in a gap = load error; at run time = step
  ERRORED, never "no limit"; in matching = "unspecified" (warning outside
  production, error in production). (Y23, Y34)

**5.4 Names and units.** (Y24, Y25, Y72, Y99) **Superseded in part by Y168:**
condition names are free and matched exactly; the shipped condition-name list
and its synonyms are dropped; only units and measurement functions stay shipped.
The bullets below describe the earlier design.
- A shipped names-and-units file (seeded from `ConditionKey` + catalog names)
  generates the Python enum, schema enum and docs table. Each dimension has one
  standard unit or a value list. Names near a shipped name get a did-you-mean
  warning (Y24).
- Shipped synonyms carry removal dates; a synonym loads with a warning; data
  stores the standard name; one synonym → two names = error. `when:` keys match
  on the standard name after synonyms apply. Autofix and CI mode are deferred
  (Y86). (Y25, Y99)
- Units: one case-sensitive symbol each with a quantity; SI prefixes; a small
  closed list of typographic variants (`Ω`, `°C`, `µ`, l/L); no ambiguous
  aliases (no `C`, no `sec`). Compatible units convert; dB/dBm don't without a
  reference; incompatible = error. pint deferred; a built-in table meanwhile
  (Y86).
- **An unknown unit in config = load error** naming file, field and fix
  (did-you-mean, or add under `units:`), checked before the run starts (Y72).
- Test arguments and sequence params may use any names; standard names matter
  only where two files must agree (`when:` keys, part ↔ instrument) (Y25).
- Project shapes in `testerkit.yaml`: see §6.

**5.5 Direction.** `direction` stays on parts and instruments, each from its
own file's perspective; matching inverts it. Apply vs measure comes from step
usage (limit → measured; setpoint → applied). Electrical rule: per net at most
one active driver; receivers unlimited; two drivers only through a declared
switch. The load check on it is deferred (Y86). (Y27)

**5.6 Families and `base:`.** `base:` is available on every definition kind
(parts, instruments, fixtures, stations); chains allowed, cycle = error. One
merge rule (Y78): keyed maps merge by key — same name replaces the inherited
entry WHOLE, new name adds, `name: null` removes (removing a name the base
lacks = load error); plain values and lists replace whole. `base:` links
definitions only; a physical copy of a design is an asset, never a `base:`
file (Y63). (Y56, Y63, Y78)

**5.7 Part pins.** Pin key = logical name (`VOUT`); `designator:` (was `name:`)
= board designator ("J1.1", "TP5"); `type:` (was `role:`) =
`signal|ground|power|reference` (Y114).

---

## 6. `testerkit.yaml`

| Key | Meaning | Row |
|---|---|---|
| `default_sequence`, `default_profile`, `default_fixture`, `default_station` | selection defaults (§1.3); no `default_part` | Y96, Y31 |
| `mock_instruments` | whole-run mock default. Order: `--mock-instruments`/`--no-mock-instruments` → `TESTERKIT_MOCK_INSTRUMENTS` → profile → this key → off. Not in sequences. | Y73 |
| `required_inputs` | identity inputs always asked | Y32 |
| `phases:` | repo-wide policy, once (Y93); one key per phase, `require: [...]`, below | Y124, Y93 |
| `dimensions:` | project condition names | Y99 |
| `units:` | project units | Y99 |

**Phase policy.** A phase is a label for how much a run's data can be trusted;
it can carry requirements (Y124). Untrustworthy runs (mocks, uncommitted
changes, no git) are relabelled `development` (Y50), and requirements follow the
stamped phase (Y124). Policy is repo-wide, once (Y93); profiles pick the phase
and can't change its list; an unknown entry = load error (Y124).

`testerkit.yaml`: `phases.<phase>.require: [...]` — a list (set) of the five
requirements (Y124):

| Requirement | Checks | When | If not met |
|---|---|---|---|
| `unit_serial_recorded` | each unit's serial is known (reported, flag, or asked) | before step 1 | run doesn't start |
| `fixture_serial_recorded` | a `serialized: true` fixture's serial scanned or reported | before step 1 | run doesn't start |
| `instruments_in_calibration` | every non-mocked declared instrument has a calibration record not past due; an instrument-reported date must agree; all connected first | before step 1 | run doesn't start, listing each; if not required: warning only |
| `measurements_linked_to_spec` | with a part in use, every measurement names a `characteristic` or `uut_pin` | end of each step | that test FAILED |
| `verify_limit_configured` | a `verify()` has a limit configured (see limit states) | when the step runs | step ERRORED (config mistake, not counted against yield) |

**Shipped defaults** (Y124): `development: [verify_limit_configured]`;
`characterization: [unit_serial_recorded]`; `validation`, `production` and any
other name: `[unit_serial_recorded, verify_limit_configured]`. Writing a list
replaces the built-in one for that phase. `testerkit init --tier factory` writes
all five for production, one comment per line (Y124, Y85). How serials are
obtained is unchanged (Y32, Y61, Y67).

**Three limit states** (Y124):
- configured → judged;
- explicit `null` → recorded, DONE, never an error, any phase (mix-and-match);
- nothing set → the phase decides: `verify_limit_configured` required →
  ERRORED; else DONE plus one warning per name.

`measure()` always records; prompts without `limit:` are DONE; a run where
nothing was judged rolls up DONE (Y124).

**Banner and messages** (Y124): every requirement in force is listed in the
start banner with the file line that turned it on, and the banner names any
built-in requirement a written list leaves out. Every stop or failure names the
requirement, that line, what was found, and the fix.

**Retired** (Y124, Y98, Y91, Y82): phase keys `calibration`, `limits`,
`traceability`, their values `warn`/`required`/`optional`, profile
`verify_requires_limit`, `--strict-traceability`, phase `guardband_pct` /
`tur_min`. No per-part or per-sequence policy (Y93). Also retired: inline `profiles:` (every profile is a file in `profiles/`) and top-level `runner:` (project-wide pytest options go in `pytest.ini` / `pyproject.toml` `addopts`); loading either = error naming the new home (Y127).

**`dimensions:` / `units:`** — dicts keyed by name. A dimension has exactly one
of `unit:` or `values: [...]` (`synonyms:` dropped, Y168). A project unit declares `quantity:` from a closed shipped
list mapped one-to-one onto pint dimensionalities; no conversion factors and no
SI prefixes on project units. Load errors: a name colliding with any
shipped or project name; a project unit equal to a shipped unit or reading as
prefix + shipped unit (`mV`); a dimension's `unit:` that doesn't exist;
comparing two different project units. (Y99)
```yaml
dimensions: {load_current: {unit: A}, attenuator: {values: [mech, elec]}}
units: {LSB: {quantity: dimensionless}}
```

**`.testerkit/`** is TesterKit's own state folder (like `.git/`): written by
the tool through the store layer, git-ignored, not project configuration. It
holds `recent:` (§7.12). `machine_id` is the only machine-wide station fact;
no machine-wide station/bench file, no bench facts in `local.yaml` (names and
schema are per project) (Y33, Y62). Machine/tool state other than bench facts
survives: `.testerkit/local.yaml` `data_dir` override; `~/.testerkit/config.yaml`
server URL, fallback data dir and session-start banner. Y62 removed only
which-station and resource names (Y117).

---

## 7. Hardware model

### 7.1 Four words, one job each (Y60)

- **role** — the test's named need; the key in a station/fixture `instruments:`
  map.
- **type** — instrument class from `InstrumentType` (canonical names; advisory;
  synonyms normalised at load).
- **definition** — the exact model/design file.
- **asset** — one physical unit.

Station/fixture map key is `instruments:`; entry fields `type`, `definition`,
`driver`, `resource_name`, `serial_number` (optional pin, Y39, Y61), `mock`, `mock_config`, `description`; `type` may be
omitted when `definition` gives it (Y60, Y105). `description:` is optional free
text, never in run data (Y105). Role `channels:` is retired (Y105).

### 7.2 One definition/asset pattern for every kind (Y64)

| Kind | Definition | Asset (`assets/`) | Run columns |
|---|---|---|---|
| Instrument | `instruments/<id>.yaml` | `instrument:` | `instruments[].definition`, `.serial_number` |
| Fixture | `fixtures/<id>.yaml` | `fixture:` | `fixture_definition`, `fixture_serial_number` |
| Station | `stations/<id>.yaml` | `station:` | `station_definition`, `station_serial_number` |
| Product | `parts/<id>.yaml` | none (a unit is never a file) | `part_definition`, `uut_serial_number` |

Definitions hold only facts true of every asset (`resource_name` is an
overridable default); `serial_number`, `hostname`, `location`, `cal_*` live
only in asset records (Y64). Class names: `PartDefinition`,
`InstrumentDefinition`, `FixtureDefinition`, `StationDefinition`,
`InstrumentAsset`, `FixtureAsset`, `StationAsset` (Y65).

**Ids.** File name = id for every definition kind; no `id:` key (a stray one is
a load error); unique per kind within a project; any duplicate, including
shadowing a definition in another root, = load error naming both sources (Y64,
Y56). **Definition roots:** any directory holding kind-named folders — a
project root, a Python package root; the loader does not descend into code
subfolders (`observers/`, `discovery/`) (Y116). **Amended by Y171:** TesterKit's
own package root is no longer a lookup root for instrument definitions — the
six generic definitions are templates copied into the project
(`testerkit init`, `testerkit instrument new --from <generic>`), and `base:`
resolves only within the project.

### 7.3 Natural keys (Y66)

id = file name (project-scoped references); natural key = what the thing
reports or has printed (meaningful across repos, cloud, MES).

| Class | Natural key |
|---|---|
| Equipment (instrument, fixture, station) | `manufacturer` + `model` + optional `revision`; optional on fixture/station definitions |
| Product | `part_number` + `revision` |

An active fixture's reported identity is checked like an instrument model (Y41).
New run columns `fixture_manufacturer`, `fixture_model`, `station_manufacturer`,
`station_model`, filled only when set (Y66). Part file: `part_number:` else its
file name; `revision:` present = that revision only, absent = all (Y31, Y87).

### 7.4 Asset records (Y65)

- One schema per kind, chosen by which definition key is present (exactly one
  of `instrument:` / `fixture:` / `station:`; no `type` field). Each model
  forbids extra keys; errors name the kind and where the field is allowed.
- Fields: `serial_number` (required, free text), `location`; station only
  `hostname`; station/fixture `instruments.<role>.{resource_name, serial_number}`;
  active fixture `resource_name`; fixture `uut_resource_name` (and per-site
  values) as a per-copy override (Y101); instrument/fixture `cal_due`,
  `cal_last`, `cal_certificate`, `cal_lab`. Instrument assets carry no
  `resource_name`/`driver`.
- File name free; identity = definition + serial. Cross-file checks at load:
  definition exists; definition + serial unique; `instruments:` keys are roles
  of that definition; `resource_name` only on a fixture whose definition has
  `driver:`.
- Asset `options` is not added now (ROADMAP Later) (Y107).
- Assets are optional (Y38).

```yaml
# stations/bench.yaml  (definition)
instruments:
  dmm:  {type: dmm, definition: example_dmm, resource_name: "USB0::...::A"}
# assets/bench_07.yaml  (one physical copy)
station: bench
serial_number: BENCH-07
hostname: lab-pc-07
instruments: {dmm: {resource_name: "USB0::...::B"}}
```
Full examples: `config-before-after.md` §3.4–3.6.

### 7.5 Identification and asset lookup (Y61, Y41, Y84, Y42, Y115, Y43)

At connect, the driver reports identity (`manufacturer`, `model`, `serial`,
`firmware`; optional `cal_due`) and the run:
1. checks model against the role's `definition` (manufacturer is recorded,
   never compared) and any pinned `serial_number:` — a mismatch stops the run in
   every phase; the error names role, expected, found, resource name and fix;
2. finds the asset record in `assets/` by definition + serial and records its
   cal facts;
3. no report + pin → `identity_source: config`; no report, no pin →
   `identity_source: none` (this stops the run only when the phase requires
   `instruments_in_calibration`; otherwise a warning, Y124).

Two identical models with neither resource name nor serial pinned = session-start
error. Asset lookup follows the `base:` chain: an asset matches if it names the
chosen definition or any it builds on; a physically different variant sets its
own `model` (Y69). Driver `driver:` is optional on definition and role; role
overrides the catalog default; a bench with no definition writes it on the role
(Y40). Runs verify declared roles at connect; full discovery scans only in
`setup` (Y59).

The same rule applies to units and fixtures: if the part's `driver:` (or an
active fixture's) reports a serial, there is no prompt; if one was also given,
both must match or the run stops (Y61).

### 7.6 Stations (Y37, Y62, Y63, Y64, Y104)

- One station schema. A design is a station definition; `base:` makes a variant
  design (e.g. adds an HV supply). A physical copy is a station asset.
  `stations/types/`, `StationType` and `validate_station_against_type` go.
- Per-bench facts live in project files, written by `setup`: one bench =
  `hostname` and role `resource_name`s in the station definition; further copies
  = asset records. Station asset lookup: `--station-serial` → `hostname` match →
  single definition with no assets; ambiguity = error; two files naming one
  hostname = load error (Y62, Y64, Y96).
- `supported_phases` is retired (unenforced); compatibility is stated by
  profile `stations:` and fixture `stations:` (Y104).
- A station file with no instance facts that another station uses as `base:` is
  a template: not selectable, not counted by the "only one" pick. `name:` is
  optional and defaults to the id. A profile's `stations:` list is an error
  only if no station can be detected (Y167).
- Committing assets is the team's choice (git-ignore `assets/` to avoid
  setup-induced demotion) (Y62).

### 7.7 Roles are the aliases (Y46, amended by Y156, Y163)

A test's role-named argument binds to the same-named station role (role
fixtures) — the intended simple path. **Amended by Y156:** sequence roles bind
to station roles by name; when names differ the profile maps them
(`roles: {<sequence role>: <station role>}`), and a step's
`roles: {<test role name>: <sequence role>}` only translates a reused test's
argument into the sequence's own role names, never a station's. Per Y163 it
applies to every request for the role within that step. The text below is the
earlier form: a step re-points with
`roles: {<test role name>: <station role>}`, checked at load; role fixtures and
`instrument("…")` both honour it. One library test can run against two identical
meters as two steps.
```yaml
- {name: rail_b, test: tests/test_rail.py::test_rail, roles: {dmm: dmm2}}
```

### 7.8 Fixtures (Y45, Y67, Y69, Y70, Y100, Y101, Y103)

- Selection: §1.3. A step needs a fixture when its test uses `pins`/connections
  or its limits name a `characteristic` needing wiring — derived and checked
  before the run starts; no `requires_fixture` flag (Y67).
- Fit: `parts: [...]` and `stations: [...]` (plural lists; a family is a
  definition id; covers every definition that `base:`s on it). Omitted = any;
  `[]` = load error. Every `uut_pin` must exist on the selected/listed parts;
  every `instrument_role` must exist on the station (Y69, Y100).
- Connections: dict keyed by name (no `name:` inside); `instrument_role:`;
  routes use `switch_role:` (Y60, Y103). `uut_resource_name` (and per site)
  stays on the fixture; an asset may override it (Y101).
- **One connection per (pin, function) per site** (Y121). A pin may have several
  connections told apart by optional `function:` (`dc_voltage` to the DMM,
  `ac_voltage` to the scope). Two on the same pin with the same function (or
  both without) in one site = load error naming both. When a characteristic
  needs a pin and more than one connection could serve it = error naming the
  candidates (replaces "first function-less wins"); the fixture manager's pin
  map follows the same rule. One connection on a pin needs no `function:`; entry
  order is irrelevant. Two drivers on one net stays the deferred check (Y27,
  Y86).
- **Sites state only what differs** (Y122). A fixture may have shared top-level
  `connections:` and `sites:` together. `sites:` stays a list (position = site
  index, Y89), each with `name`, `uut_resource_name` (Y101) and optional
  `connections:`. A site's connection entry changes only the fields it names
  (e.g. `instrument_channel`): a named exception to whole-replace (Y78/Y79), like
  the asset overlay (Y59/Y64). A site key not in the shared `connections:` adds
  a site-only connection and must be complete (`uut_pin`/`net` +
  `instrument_role`), else load error. Y121 is checked per site after merging.
- **Wiring check** is an ordinary test step, no special feature: protect it with
  `on_fail: stop` (Y20) and `requires:` on dependents (Y8). Identity checks at
  connect still run (Y41, Y96); the step covers only the signal path (Y123).
- `serialized: true` (opt-in): `--fixture-serial` → env
  `TESTERKIT_FIXTURE_SERIAL` → prompt; asked only when the selected fixture is
  serialized and the phase requires `fixture_serial_recorded` (Y124); never in
  development unless listed; never in
  the recent list; not a `required_inputs` entry. The scanned serial must belong
  to an asset of that definition (or be new). An active fixture (`driver:`)
  reports model + serial, checked, no prompt. Wiring-only fixtures need no asset
  (Y45, Y67, Y98).
- An active fixture carries `driver:`, `resource_name`, built-in `instruments:`.
  Where an instrument belongs = what physically carries it: stays on the bench
  → station `instruments:`; leaves with the fixture → fixture `instruments:`;
  one role namespace, duplicate = load error. Instruments a fixture needs are
  derived from its connections + built-ins, checked at load (Y70, Y69).
- `part_id`, `part_family`, `part_revision`, `station_types` are retired (Y69).

### 7.9 Setup and discovery (Y68, Y70, Y133, Y136, Y106, Y71)

- **Command groups (Y136):** one singular group per kind, verbs as
  subcommands: `station list | show <name> | setup | check`,
  `fixture list | show <name> | setup <name> | check <name>`,
  `instrument list | show <name>` (definitions), `asset list | show <serial>`,
  `part list | show <name>`, `sequence list | show <name>`,
  `profile list | show <name>`. Folders stay plural (a folder holds many; a
  command acts on a kind). This replaces plural `stations list` (Y56) and
  `sequences list` / `profiles list|show` (Y18).
- `testerkit station setup` (replaces `station init` and `station update`; not
  `testerkit setup`): scans every installed instrument discovery plugin; asks only what a
  scan can't know (role names, which station, cal dates — skippable). Writes
  `stations/<id>.yaml`; `instruments/<id>.yaml` with `manufacturer`, `model`,
  `type` only when an answering model has no definition; `assets/<any>.yaml`
  only for per-asset facts. A re-run shows differences and writes only those
  after confirm.
- `testerkit station check` (replaces `station validate`; one command, `--strict` retired, Y126): connect-time checks
  without tests. "validate" = config files are correct, no hardware (`testerkit validate`); "check" = the hardware is what the files say (Y126). `testerkit fixture setup <name>`: same for an active fixture.
- **Discovery plugins are two base classes, no attribute (Y133, amends Y70):**
  `DiscoveryProtocol` is renamed `InstrumentDiscovery`; a new
  `FixtureDiscovery` is for fixtures that identify themselves. Both have the
  same two methods: `discover() -> list[str]` (resource names) and
  `get_info(resource_name) -> InstrumentInfo | None` (the `resource_name`
  rename is Y102). A subclass that sets `name` registers itself; the base
  classes set no `name`. One registry; setup filters by class (`isinstance`);
  entry point group `testerkit.discovery` unchanged. Y70's `kind` attribute is
  retired (every candidate attribute name collided: `kind` with Y60, `type`
  with instrument `type: dmm`, `discovers` reads as "discovers DMMs"). There
  is no `types = [...]` list: setup learns the type from the reported model's
  definition; add one only if setup must skip plugins before scanning. No
  `unit` kind. Fixtures with instruments/controllers are an
  advanced tier; docs lead with station instruments + fixture wiring (Y70).
- **Observers (Y135):** an observer adapts a driver library and records what
  passes through. The strings it keys on name driver libraries (PyMeasure,
  nidaqmx, pymodbus…), not protocols: `observer_protocols` →
  `driver_libraries`; `detect_protocol` → `detect_driver_library`;
  `get_observer_class(protocol)` → `get_observer_class(driver_library)`; "observer
  protocol name" → "driver library name". `DriverObserver`, the word
  "observer" and the `testerkit.observers` entry point stay.
- Instrument definitions use optional `datasheet:` (path or URL): present =
  checked against it; absent = not checked; no verdict effect. `scaffold:` is
  retired (Y106).
- No config migration tool; old keys fail at load; a tool is a ROADMAP follow-on
  (Y71).

### 7.10 Calibration gate (Y44, Y84)

`instruments_in_calibration` in a phase's `require:` (§6, Y124) covers every
non-mocked declared instrument (station roles and fixture `instruments:`, Y70;
shared multi-site roles included), all connected before
step 1; stops on no record, past due date, or an instrument-reported cal date
conflicting with the record; the error lists the roles. Not required = warning
only. Profiles can't loosen it; no CLI override.
Workaround = a committed policy change or a local edit, which dirties git and
demotes the run to `development`. A driver may report `cal_due` (optional
attribute); no fallback query (Y84).

### 7.11 Part identity (Y31, Y66, Y96)

- `--uut-part-number` (+ `--uut-revision`) is the only selector; the part file
  is looked up case-insensitively. `--part` is removed.
- Duplicate (part number, revision) = load error; a broken part file = error,
  not skipped. Multi-site = one part number + revision per session, one serial
  per site.
- Unit says nothing → values copied from the part file (`uut_identity_source:
  config`); a unit-reported revision mismatch stops the run (Y66, Y108).
- The operator UI runner passes the part number, not `--part=<id>` (Y31).

### 7.12 Prompts and recent inputs (Y32, Y33, Y61, Y98)

- Identity values resolve once at session start: flag → env → prompt, one prompt
  path (terminal or UI dialog). Development never prompts (missing = error
  listing choices). Serial is not prompted when the hardware reports it (Y61);
  a prompt for part number / revision only when ambiguous; anything in
  `required_inputs` always. Whether the serial must be known before step 1 is the
  phase's `unit_serial_recorded` requirement (§6, Y124). Auto-confirm never
  supplies an identity value.
- Order: operator, part number, revision, lot, other inputs, serial last.
  Headless: flag/env or an error naming both.
- Prompts offer the last 3 values per field (newest first) + "Enter new" (never
  serials), stored as `recent:` in `.testerkit/local.yaml`, read only when a
  prompt shows; no expiry key. The UI shows the same as a dropdown.

### 7.13 Switch protection (Y48)

Engine behaviour; 16 tests first (5 characterize today, 11 prove the rule).
- A closed route is owned per channel, across processes, from just before close
  to just after open. Key = (switch address, channel), never role name.
- A route takes all its channels in sorted order, all or nothing; a conflict
  waits, then errors naming the owner (pid, station, site, connection, since).
- A short per-switch command gate serializes `close_channels`/`open_channels`/
  `open_all` (not held while measuring).
- Switch-wide use only when no other process owns a channel on that switch.
- Teardown opens only this process's own routes, never `open_all`.
- Crash: the lock self-frees, the channel is recorded as orphaned, the next
  acquirer opens it first, a new session opens orphans at start; recovery never
  uses `open_all`.
- The routed instrument stays covered by its step reservation; a route may close
  only while the step holds it.
- Limits: only `open_all`/role-fixture use is gated; single PC; orphan recovery
  could open a power-holding relay.

### 7.14 `testerkit init` (Y85)

Tiers `bringup` / `bench` / `factory` match the progression. `bringup`:
`tests/test_example.py` with inline limits, mock fixtures, `testerkit.yaml`
`mock_instruments: true`. `bench`: + `stations/starter.yaml`, `parts/example_part.yaml`,
`fixtures/example_fixture.yaml`, `sequences/example.yaml` (one step),
`default_sequence`, `default_fixture`. `factory`: bench + `profiles/production.yaml`,
`profiles/characterization.yaml`, `phases:` (all five requirements written for
production, one comment per line, Y124). Nothing written to `assets/` or project `instruments/`; no
sidecars. Every tier passes `pytest` on a fresh clone with no hardware.
Starter `addopts` drop `--station` and `--uut-serial` (Y113).

---

## 8. Run records

### 8.1 Run columns (Y64, Y66, Y36, Y45, Y108)

| Column | Notes |
|---|---|
| `part_definition`, `part_name`, `part_revision` | from the part file |
| `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` | what the unit said |
| `uut_identity_source` | `reported` \| `entered` \| `config` (Y108) |
| `station_definition`, `station_serial_number`, `station_name`, `station_hostname`, `station_location`, `station_manufacturer`, `station_model` | |
| `fixture_definition`, `fixture_serial_number`, `fixture_manufacturer`, `fixture_model` | |
| `sequence_id`, `profile_id` | from `--sequence` / profile `sequence:` / `default_sequence` (Y119), `--test-profile`/`default_profile`; empty on bare runs |
| `test_phase`, `machine_id`, `operator_id` | |

Retired: `station_id`, `station_type`/`station_family`, `fixture_id`, `part_id`
(Y64). No demotion-reason column (Y50). Flags use hyphens, columns underscores;
a CLI flag may be a shortened column name (Y36).

### 8.2 Step columns — 13 → 10 (Y76)

| Column | Notes |
|---|---|
| `step_name` | the name as written (bare pytest: function/class name) |
| `step_path` | names through sub-sequence calls (`temp_points/rail`); same string profiles use |
| `step_type` | `test` \| `sequence` \| `prompt` (extensible) |
| `step_target` | the value of `test:`/`sequence:`/`prompt:` (a prompt step's = its message text, Y87) |
| `step_index`, start/end, `step_retry`, `step_markers`, outcome | kept |
| `step_message` | nullable; why the step ended as it did (skip reason, error text, termination cause); empty for PASSED/FAILED (Y147) |

The run row's `inputs` / `outputs` hold the top sequence's params and any value
recorded with `level="run"`; `run_context` / `RunContext` are gone (Y151, Y153).

Dropped: `step_node_id`, `step_module`, `step_file`, `step_class`,
`step_function`. Unique key `(step_path, step_retry, vector_outer_index)`
unchanged.

In a plain pytest run a test class's own group row has `step_type: sequence`
and `step_target:` the class's node id (Y134 (4), Y13, Y76). `VectorStarted` /
`VectorEnded` `node_id` and the item keys of `StepsDiscovered` follow Y113 the
same way as step events: `step_target`, code-identity fields dropped (Y134 (3)).

### 8.3 Measurement columns (Y58, Y77)

`name`, `characteristic` (was `characteristic_id`), `instrument_role` (was
`instrument_name`), `instrument_channel`, `uut_pin`, `fixture_connection`,
`spec_ref`, `limit_low`, `limit_nominal`, `limit_high`, `limit_comparator`. The instrument's
resource and all instrument data live once in `instruments[role]`
(`instrument_resource` is removed).

### 8.4 Instrument entry — one per role (Y42, Y52, Y60, Y108, Y109, Y115)

Both events (run start: declared definition → role → asset; connect: live
identity + asset by live serial) stay in the append-only log; the run row's
`instruments[]` takes each field's latest non-empty value.

| Field | Notes |
|---|---|
| `role` | was `name` |
| `definition` | the definition id (was `id`, which duplicated the role) |
| `manufacturer`, `model`, `serial_number`, `firmware`, `cal_*`, `resource_name`, `protocol`, `driver`, `mocked` | instance fields, bare (nested rule) |
| `identity_source`, `cal_source` | `reported` \| `config` \| `none` |
| `connected` | `true` \| `false`; a run that stops before connect keeps the declared entry with `false` |

`*_source` values are the same words everywhere; the unit adds `entered`
(Y108, Y109). Identity-check detail goes in the existing `IdentityVerified`
event (Y43). Events follow: `InstrumentConnected`, `InstrumentDisconnected`,
`CalibrationWarning`, `RunStarted`, step events (`step_type`/`step_target`),
`ChannelStarted`/`ChannelDescriptor` (`instrument_resource_name`,
`source_method`) (Y102, Y113); the local file record
`FileArtifactMetadata.resource` (beside `instrument_role`) →
`instrument_resource_name`, same shape and rule as channels (Y134 (2)). Instrument events carry bare fields that follow the run `instruments[]` entry: `InstrumentReserved`/`InstrumentReleased` `instrument_id` → `role` and `resource` → `resource_name` (Y57, Y125); `InstrumentSet`/`InstrumentConfigure` `resource` → `resource_name` (Y125).

### 8.5 Latest key (Y83)

First/latest run per `(uut_part_number, uut_serial_number, test_phase,
sequence_id)`: adds sequence, drops station. A bare run's empty `sequence_id`
forms its own group and never hides a sequenced run; the UI groups by sequence
(Y29, Y83).

### 8.6 Naming rule (Y80)

1. `_id` identifies one thing and is not a label (generated, assigned outside,
   or a config file name).
2. `<kind>_definition` + `<kind>_serial_number` for hardware only.
3. `name` = what a person named it; with a file, the thing has an id and `name`
   is a label (`station_name`, `part_name`); with no file, the name is also the
   reference (`step_name`, `site_name`, measurement `name`).
4. A reference to a named entry inside a file = entry kind with owner in front
   (`uut_pin`, `fixture_connection`, `instrument_role`; `characteristic` short
   form, Y77).
5. Prefix names the thing described (`uut_` = the unit and its connection
   points); nested record fields are bare (Y52).
6. Industry words stay whole (`serial_number`, `part_number`, `lot_number`,
   `revision`, `manufacturer`, `model`, `hostname`, `resource_name`).

Named exceptions: `test_phase` (Y35), `spec_ref`, `--test-profile`. No older
data is kept; the schema stamp moves to the next pre-1.0 epoch (Y52).
`resource_name` is the one word for the string a driver uses to reach a device;
the unit's is `uut_resource_name` (Y57, Y101, Y102). The `--operator` help text
reads "Operator id (badge or login)" (Y80).

---

## 9. Deferred

**To the test-code pass (Y49):** (Python generator helpers are no longer
deferred: Y165, built with the L9 cleanup); typed connection
values, `vectors.values()`,
scan/loop patterns, channel delivery, retiring `context.connections`, markers,
`pins`, `routes`, `fixture_manager`; interface type hints, mocks from the driver
class and the import-error rule (a stated hint with an unimportable driver =
load error on real hardware, listed unchecked under mocks, Y40); setpoint taken
from a characteristic in `params`; marker helpers (`testerkit_roles`,
`characteristic()`, `connection()`); the six binding-mixture errors; fixture
connections as test arguments; `verify(..., unit=)` units (Y72); `verify(str)`
typed text measurements (Y75); the vector preview / `profile show` printing
mode and retry grain (Y47). Research kept in `.tmp/yaml-sweep/fable-asset-model.md`
§3A–3C′.

**ROADMAP Later:**
- Net driver-contention check (Y27, Y86).
- Continuity/hardware checks runnable outside a sequence, to check a station or
  fixture's wiring itself (Y123).
- Synonym autofix + CI mode; pint (Y25, Y86).
- YAML step calling a test class (Y13, Y86).
- Inline loop step (`sweeps:` + inline `steps:`); exposing values from a group
  (Y88).
- `expr` formula limits (Y81); auto-answer fallback to a limit's exact `EQ`
  nominal (Y112).
- Asset `options:` + `*OPT?` reading + definition capability per option (Y107).
- `testerkit.definitions` entry point for vendor packages, with id namespacing
  (Y116).
- Config migration tool, if needed (Y71).
- `step_description` column if cloud reports need it (Y110).
- Always-run cleanup step (`always: true`) (Y20); the friend's all-of / absent
  keyed forms (Y22).
- Measurement uncertainty & signal path, paired heads; where switching is
  declared (Y27, Y28).
- Cross-repo bench linking (cloud follow-up) (Y64).

---

## 10. Open decisions and verify during build

**Open owner decisions: none.** (Y86, Y112, Y113–Y137; Y133–Y137 closed the five gaps found while writing the execution plan; Y119, Y120 and Y124
closed the last open decisions 1, 2, 6, 7). Unknowns that remain are build-time
checks. Build-process items (validator-first release, YAML reader, the renamed
CLI/MCP command list) are written in the execution plan, not here (Y117).

**Prototype gate (before building on §3), from Y14** (start from the unmerged
`feat/sequence-hierarchy` branch):
1. Two instances of one test record as two steps (distinct `step_name` /
   `step_path`), not a retry.
2. `params` overrides a test argument that has a code default, via a supported
   pytest route.
3. A step runs a test from an installed package.

**Other checks:**
- Today's part `base:` merge vs the Y78 rule, so existing variants don't change
  silently (Y78).
- Store duplicate-key check built before profiles rely on dict keys (Y88, Y89).
- Shipped names-and-units file exists before the dimension/unit checks (Y99).
- `pydantic>=2.5` for the callable discriminator: verify on PyPI before bumping
  (Y65).
- Wheel includes the shipped YAML after the `instruments/` move; loader skips
  code subfolders; `find_catalog_dirs` path updated (Y116).
- Nested-struct null-fill across old/new parquet for new instrument-entry fields
  (Y43).
- Switch protection: the 16 tests first (Y48).
- Fixture `pins` inherited through `base:` for the load check (Y69).
- Fixture selection (`find_fixture_file`) and station single-file step
  (`find_station_file`) need building; part already has `_autodiscover_part`
  (Y96).
- Shipped definitions use synonyms (`scope`, `fgen`, `eload`): rewrite to
  canonical `InstrumentType` names; drop `scaffold` from six shipped generics;
  rename the datasheets skill's fast path (Y60, Y106).
- Session-line wording settled at build time (Y113).
- Both auto-answer paths change (`prompts/core.py`, `api/dialogs/manager.py`)
  (Y112).

---

## 11. Retirement tables

### 11.1 Retired keys, folders, columns, flags

| Retired | Replacement | Row |
|---|---|---|
| `catalog/` folder | `instruments/` | Y59 |
| asset files `instruments/<role>.yaml` | `assets/<any>.yaml` | Y59, Y65 |
| `src/testerkit/catalog/generic/` | `src/testerkit/instruments/` | Y116 |
| `stations/types/`, `StationType`, `validate_station_against_type`, `settings: dict` | station definition + `base:` | Y37, Y53 |
| sidecars `tests/<module>.yaml` | one-step sequence | Y15 |
| profile `extends`, `facets` | sequence step, `test_phase:` | Y7, Y17 |
| profile `phase:` | `test_phase:` | Y35 |
| profile `tests:` | `steps:` dict keyed by `step_path` (or test name / node id without a sequence) | Y118, Y120 |
| profile `sequences: [...]` list, cross-sequence error, name-vs-path meanings | profile `sequence:` (singular); `steps:` keys are `step_path`s | Y118 |
| profile `markexpr`/`keyword` | removed; a profile carries no pytest selection (Y120's "sequence-less profile may bundle pytest selection" dropped); `-m`/`-k`/paths on the command line | Y128, Y130 |
| profile `runner:` (`addopts`, `plugins`, `parallelism`, `timeout`, `markers`) and any profile `addopts:` | removed; a profile containing `addopts:` = load error naming the home: project-wide `pytest.ini` / `pyproject.toml`, per-run command line (`-p` plugins, `-n` parallelism). Timeout → step/sequence `marks: [{timeout: N}]` | Y92, Y128, Y129, Y130 |
| step/sequence `runner.markers` | top-level `marks:` (list of single-key plugin marks; `testerkit_*` mark or `parametrize` = load error; reference "escape hatches" only, never in examples); config marks prepended so they beat decorators for single-valued marks | Y128, Y129, Y131 |
| `testerkit.yaml` inline `profiles:`, top-level `runner:` | profiles only in `profiles/`; project-wide pytest options in `pytest.ini` / `pyproject.toml` | Y127 |
| error "Profiles are declared … but no profile was selected" | run with no profile + a tip line | Y132 |
| `apply_profile_addopts_env` and its header line | removed (profile addopts never took effect) | Y130 |
| `InstrumentReserved` / `InstrumentReleased` `instrument_id`, `resource`; `InstrumentSet` / `InstrumentConfigure` `resource` | `role`, `resource_name`; `resource_name` | Y57, Y125 |
| `DiscoveryProtocol.get_info(resource)`; `--operator` help "Operator name" | `InstrumentDiscovery.get_info(resource_name)`; "Operator id (badge or login)" | Y102, Y133, Y80 |
| `DiscoveryProtocol` (and Y70's `kind` attribute) | `InstrumentDiscovery` + new `FixtureDiscovery`; no `kind`, no `types` list | Y133 (amends Y70) |
| observer `observer_protocols`, `detect_protocol`, `get_observer_class(protocol)`, "observer protocol name" | `driver_libraries`, `detect_driver_library`, `get_observer_class(driver_library)`, "driver library name" | Y135 |
| `testerkit stations list` (plural group) | `testerkit station list` / `show <name>` | Y136 (replaces Y56's spelling) |
| `testerkit sequences list`; `profiles list|show` | `testerkit sequence list|show`; `profile list|show` | Y136 (replaces Y18's spelling) |
| `testerkit catalog datasheet`; `testerkit instrument list|show|cal` (asset files) | `testerkit instrument datasheet`; `testerkit asset list|show|cal` | Y87, Y136 |
| HTTP `/instruments/catalog/…`; `/instruments/assets…` | `/instruments/…` (definitions); `/assets…` | Y134 (1), Y59 |
| `FileArtifactMetadata.resource` | `instrument_resource_name` | Y134 (2), Y102 |
| `VectorStarted` / `VectorEnded` `node_id`; `StepsDiscovered` item `node_id`, `file`, `module`, `class_name`, `function` | `step_target`; code-identity keys dropped | Y134 (3), Y113 |
| `--sequence X` plus test paths / `-k` / `-m` (undefined) | narrows the sequence's steps (plus their `requires:`); others recorded not selected | Y137 |
| profile `station_type:`, fixture `station_types`, `station_family` | `stations: [...]` | Y90, Y69, Y64 |
| profile `verify_requires_limit` | `verify_limit_configured` in `phases.<p>.require` | Y124 |
| phase keys `calibration`, `limits`, `traceability` and values `warn`/`required`/`optional` | `phases.<p>.require: [...]` | Y124 |
| `--strict-traceability` | `unit_serial_recorded`, `fixture_serial_recorded`, `measurements_linked_to_spec` in `require` | Y124 |
| fixture `connections:` XOR `sites:`; "first function-less connection wins" | shared `connections:` + `sites:` overrides; one connection per (pin, function) per site | Y121, Y122 |
| Python generator helpers in this pass | built with the L9 cleanup, matching YAML exactly (Y165, which un-defers Y117) | Y117, Y165 |
| phase `guardband_pct`, `tur_min`, `--guardband` | per-limit `guardband_pct` | Y82 |
| `--part` | `--uut-part-number` | Y31 |
| facet flags | `--test-profile` / `default_profile`, `--test-phase` | Y17, Y132 |
| `gate:`, `expect:`, `confirm:` step, `prompt_type: input` | `prompt:` step, singular `limit:`, `text` | Y75 |
| step key `id:` | `name:` | Y76 |
| `aliases:` (dormant) | `roles:` | Y46 |
| `id:` key on definitions; `name:` in dict entries | file name; dict key | Y64, Y103 |
| `catalog_ref`, interim `model:` / `instrument_id:` | `definition:` | Y60 |
| role `resource:` / `resource` | `resource_name` | Y57 |
| role `channels:`; station `supported_phases` | fixture `instrument_channel`; profile/fixture `stations:` | Y105, Y104 |
| asset `id`, `protocol`, `driver`, `resource`, `info.*`, `calibration.*` | per-kind asset fields | Y65, Y38 |
| `scaffold:` | optional `datasheet:` | Y106 |
| role-name join of asset to station | lookup by definition + serial | Y38, Y61 |
| fixture `part_id`, `part_family`, `part_revision`; connection `instrument:`; route `switch:`; `uut_resource` | `parts:`, (none), `instrument_role`, `switch_role`, `uut_resource_name` | Y69, Y60, Y101 |
| part pin `name:`, `role:` | `designator:`, `type:` | Y114 |
| `min`/`max`/`above`/`below` | `low`/`high` + `comparator` | Y22, Y24 |
| limit forms `lookup`, `steps`; `expr` | bands; `expr` deferred | Y81 |
| bands first-match order | covered subsets | Y34 |
| `linspace`/`arange`/`logspace`/`geomspace`/`range`, positional lists, `"a:b:c"` | `linear`/`logarithmic`/`repeat` | Y11 |
| run `part_id`, `station_id`, `fixture_id`, `station_type` | `*_definition` | Y64 |
| step `step_node_id`, `step_module`, `step_file`, `step_class`, `step_function` | `step_target`, `step_type` | Y76 |
| measurement `characteristic_id`, `instrument_name`, `instrument_resource` | `characteristic`, `instrument_role`, read from `instruments[role]` | Y77, Y52, Y58 |
| `instruments[].name`, `.id`, `.resource` | `role`, `definition`, `resource_name` | Y52, Y60, Y57 |
| `ChannelStarted.resource`, `.method` | `instrument_resource_name`, `source_method` | Y102 |
| `TESTERKIT_UUT_RESOURCE` | `TESTERKIT_UUT_RESOURCE_NAME` | Y113 |
| `~/.testerkit/config.yaml` station setting; `.testerkit/local.yaml` bench facts | project files written by `setup` | Y62 |
| `A4` ("`mock_instruments` leaves `testerkit.yaml`") | stays; profiles may set it | Y73 |
| `testerkit station init` / `update` / `validate` | `station setup` / `station check` (`--strict` retired) | Y68, Y126 |
| test class's own group row (unspecified) | `step_type: sequence`, `step_target` = the class's node id | Y134 (4) |
| demotion-reason field | derivable from existing columns | Y50 |
| `_auto_confirm` first choice / empty string | `auto_answer(s)` | Y75, Y112 |

### 11.2 Old IDs

| Old ID | Now |
|---|---|
| S1, S2, S3 | §3.1, §3.2, §4 |
| Y1, Y5 | context |
| Y2 | P4, §5.2 (narrowed by Y81) |
| Y3, Y6, Y11, Y12, Y47 | §3.5 |
| Y4 | context; keys only (Y22), friend's model via bands (§5.3) |
| Y7, Y16, Y17, Y18 | §4 (Y18's `sequences:` list replaced by Y118) |
| Y8, Y19, Y20 | §3.7 (`gate:` replaced by Y75) |
| Y9, Y33 | §6 (`.testerkit/`), §7.12; Y9 amended by Y62, Y73 |
| Y10 | P6, §1.2 |
| Y13, Y21 | §3.3, §3.4, §3.10–3.12; profile-path clause replaced by Y88/Y89 |
| Y14 | §3.1, §10 |
| Y15 | §3.13 |
| Y22–Y25 | §5.1, §5.3, §5.4 (Y23 first-match replaced by Y34) |
| Y26 | §6 (guardband/`tur_min` retired by Y28, Y82) |
| Y27 | §5.5 |
| Y28 | P9, §9 |
| Y29, Y30 | §3.12, §8.5 |
| Y31, Y96 | §1.3, §7.11 |
| Y32, Y61 | §7.5, §7.12 |
| Y34 | §5.3 |
| Y35, Y36 | §4, §8.1 |
| Y37, Y56, Y63 | §5.6, §7.6 |
| Y38, Y39, Y40, Y41 | §7.4–§7.5 (key names replaced by Y60) |
| Y42, Y43, Y52, Y115 | §8.4 |
| Y44, Y84 | §7.10, §6 (amended by Y124) |
| Y45, Y67, Y69, Y70, Y100, Y101, Y121, Y122, Y123 | §7.8 |
| Y46 | §3.2, §7.7 |
| Y48 | §7.13 |
| Y49 | scope line, §9 |
| Y50 | P2, §8.1 |
| Y51, Y76 | §3.2, §3.3, §8.2 |
| Y53 | §1.1, §3.4 |
| Y54, Y55, Y74, Y94 | §3.4, §4 |
| Y57, Y58, Y102 | §8.3, §8.6 |
| Y59, Y60, Y64, Y65, Y66, Y116 | §1.2, §7.1–§7.4 |
| Y62 | §7.6 |
| Y68, Y70, Y71, Y106, Y107 | §7.9, §9 |
| Y72, Y99 | §5.4, §6 |
| Y73 | §6 |
| Y75, Y112, Y113 | §3.8, §3.9 |
| Y77, Y80, Y108, Y109 | §8.3, §8.6, §8.4 |
| Y78, Y79 | §1.5, §5.6, §4 |
| Y81, Y82, Y91, Y93, Y98, Y124 | §5.2, §6 (Y91, Y98 amended by Y124) |
| Y83 | §8.5 |
| Y85, Y87 | §7.14, §10 |
| Y86 | §9 |
| Y88, Y89, Y95 | §3.3, §4 (profile-key parts replaced by Y118) |
| Y117 | §1.5, §3.5, §6, §9, §10 |
| Y118, Y119, Y120 | §1.3, §3.12, §4 (Y120's pytest-selection clause dropped by Y130) |
| Y103 | P11, §7.8 |
| Y125 | §1.3, §4, §8.4 |
| Y126 | §7.9 |
| Y127 | §6, §11.1 |
| Y128, Y129, Y130 | §3.2, §3.6, §4, §11.1 (Y129 amends Y92/Y128; Y130 amends Y120/Y128/Y129: no `runner:`, no profile `addopts:`, only `marks:`) |
| Y131 | §3.2 |
| Y132 | §1.3, §4, §11.1 |
| Y133 | §7.9, §11.1 (amends Y70: no `kind`) |
| Y134 | §8.2, §8.4, §11.1 (routes: §11.1 only) |
| Y135 | §7.9, §11.1 |
| Y136 | §4, §7.9, §11.1 (replaces the plural spellings of Y18, Y56) |
| Y137 | §1.3, §11.1 |
| Y90, Y92, Y97, Y104, Y105, Y110, Y111, Y114 | §4, §3.6, §7.1, §5.7 |
| Decisions-doc A/B/C/D/E rows, Asset 1–22, O/T/AD ids | mapped by the rows above; see the decisions doc's retirement table. AD12 → Y121, AD15 → Y122, AD16 → Y123; O5 E1/E2 → execution plan (Y117) |
| Proposal D1–D14, Fable 1–15 | mapped in the decisions doc; superseded by this page; D6, D9 settled by Y81, Y27 (Y117) |

---

## 12. Conflicts found

Every conflict listed in the earlier draft is now resolved by a decision row.

| # | Was | Resolved by |
|---|---|---|
| 1 | Profile step-name matching across sequences (Y88 vs Y89/Y94) | Y118: one profile, one sequence; every `steps:` key is a `step_path`; Y88's error and Y89's name-vs-path meanings are replaced. Y119, Y120 settle selection and the no-sequence case |
| 2 | Serial prompting by phase (Y32 vs Y98) | Y124: `unit_serial_recorded` / `fixture_serial_recorded` in each phase's `require:`; shipped defaults per phase; the "configured" wording is gone |
| 3 | Machine-local files (`data_dir`, server URL, banner) | Y117: they survive; Y62 removed only which-station and resource names |
| 4 | AD12 one connection per pin | Y121 (one per pin + function per site) |
| 4 | AD15 sites state only what differs | Y122 (shared `connections:` + `sites:` field-level overrides) |
| 4 | AD16 wiring check | Y123 (ordinary test step; continuity checks outside a sequence on ROADMAP Later) |
| 5 | Old O5 E1/E2 | Y117: build-process items, moved to the execution plan |
| 6 | Proposal D9 / D6 "still open" | Y117: stale references removed (settled by Y27, Y81) |
| 7 | Command-line tier of the override order | Y117: run-level flags only; no flag overrides step fields |
| 8 | CLI/MCP command names | Y117: written in the execution plan following Y87 |

**No conflicts remain.**
