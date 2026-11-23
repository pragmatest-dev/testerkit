# TesterKit configuration — final design

**This page is the single current statement of the config redesign.** It is
built from the decision log `sequences-and-yaml.md` (rows Y1–Y116; later rows
win where they say amends / replaces / retires). That log is history. The
companion `config-before-after.md` has the full rename table and before/after
examples; this page cross-references it instead of repeating them.

Every claim cites a row, like (Y96). Nothing below is built yet. The code still
has sidecars, facets, profile `extends`, `catalog/`, role-name joins and
numpy-named generators.

**Scope of this pass (Y49):** YAML/config, data records and engine behaviour.
Test code keeps today's API; its simplification is a later pass (§9).

**Status:** all owner decisions are made (Y86, Y112). There are no open owner
decisions. What remains is build-time checking (§10) and the "Conflicts found"
list at the end (§12), which only flags places where rows disagree or are
silent.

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
| Sequence | `--sequence` → `default_sequence` → never auto |
| Profile | `--test-profile` → `default_profile` → never auto |

Every choice is announced in one session line naming what and why. Adding a
second file never changes the answer silently: the command becomes an error
listing the files (Y96). Off switches: `--no-test-profile`, `--no-sequence`
(Y97). A scan never selects a fixture definition (Y67).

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

Exceptions, stated once (Y79, Y82): innermost spec band wins (Y34); `base:`
merge (Y78); asset overlay of per-asset fields (Y59, Y64). Part files are never
patched by sequences or profiles (Y15, Y21). Profile top-level `params:` sets a
sequence's defaults, the lowest tier (Y74, Y94, §4).

### 1.6 Reference forms

| Form | Meaning | Row |
|---|---|---|
| `characteristic: rail_3v3` | limit numbers come from the part | Y77 |
| `{param: name}` | a value from the sequence's declared params | Y21, Y55 |
| `{output: step_name}` | an earlier prompt answer; implies `requires:` | Y75 |
| `{linear: {start, stop, count\|step}}` | generators; also `logarithmic`, `repeat`; same in Python | Y11 |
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
| P1 | Every key works or is rejected; every mistake fails with file, field and the fix (Y71: old keys fail at load with did-you-mean). Warnings: unbound param (§3.4), synonym and near-synonym (§5.3), uncovered range in matching outside production (§5.2). Recorded, not warned: unchecked identity (§7.6). |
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

A test or call step carries today's marker fields — `limits`, `params`,
`sweeps`, `mocks`, `retry`, `prompts`, `characteristics`, `connections` — plus
`requires`, `on_fail`, `roles`, `description`, `auto_answers`, `runner` (Y12,
Y13, Y46, Y49, Y92, Y110, Y112). Wiring keys stay as today (Y49).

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
  or call's `params:` assigns values. `testerkit sequences list` shows the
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
- Values: a list, a generator, or `{param:}`. Generators, identical in Python
  and YAML, arguments always named (Y11):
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
fields a step does — `limits`, `retry`, `prompts`, `mocks`, `runner`, plus
`params`, `sweeps` — as defaults for its test steps. Keyed maps merge by key;
a step's `v_rail` replaces the sequence's whole. A call step carries the same
fields; they apply to the callee's test steps at the "calling step" tier. The
caller's own sequence-level defaults do not flow into the callee. Prompt steps
keep their own singular `limit:`. (Y111, Y78, Y79)

**3.7 Flow control.** (Y8, Y19, Y20, Y75)
- `requires: [names]` — running X also runs what X requires, transitively, in
  sequence order, in this run; may name a call step, which must pass whole.
  A failed requirement → X SKIPPED with the reason. Requiring a later step, a
  cycle, or a profile-skipped step = load error.
- `on_fail: continue` (default for every step type) | `stop`, at sequence, step
  or profile-by-name. `stop` = pytest `-x` semantics, after retries; inside a
  loop or call it ends the run unless the calling step says `continue`.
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
  `on_fail: continue`; steps that `require:` it are SKIPPED); operator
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
sequence; only profiles can (§4). Built after the prototype. (Y21, Y88, Y89)

**3.12 Bare pytest / IDE runs.** (Y21, Y29, Y30)
- A sequence applies with `--sequence`, or with no test paths and
  `default_sequence`. Otherwise code defaults, always; never an automatic step
  pick.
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
| `sequences: [...]` | scope; required when `steps:` or `params:` is present | Y18, Y74 |
| `params:` | sets the sequence interface's defaults (lowest tier); a call site's value or a sweep over that param still wins; undeclared name = load error | Y74, Y94 |
| `steps:` | dict of overrides, see below | Y89, Y95 |
| `fixture:` | selects the fixture definition | Y16, Y67 |
| `stations: [...]` | station definitions the profile may run on (a `base:` child counts); a check at run start, not a selector; omitted = any | Y90 |
| `mock_instruments:` | whole-run mock switch | Y73 |
| `auto_confirm:` | CI switch (§3.9) | Y112 |
| `on_fail:` | default | Y18 |
| `runner:` | escape hatch, `runner.addopts`; `markexpr`/`keyword` stay forbidden | Y92, Y18 |

- **Profile `steps:`** is a dict keyed by a step **name** (no `/`: that step
  wherever its sequence runs) or a step **path** (with `/`: from the top level
  of a scoped sequence through call steps to one call site; same string as data
  `step_path`). When both match, the path wins. Each entry replaces whole
  (Y79); a path entry must restate what it keeps (Y94). No nested `steps:`; the
  path string is the only spelling for depth (Y95). Every key must match at
  least one step in scope; unresolved path or no match = load error;
  `profiles show` lists what each key matched (Y89, Y94).
- A profile is the only place that may reach inside a called sequence (Y89).
- **May:** change any step field; `skip: true` (SKIPPED with reason); override
  `on_fail`; override a prompt's whole `prompt:` (Y79, Y113). **May not:** add
  or reorder steps; skip a required step; use `markexpr`/`keyword`. Every
  target must exist. (Y18, Y113)
- `limits:`/`params:`/`prompts:` entries merge by key: a named entry replaces
  whole, unnamed untouched, `name: null` removes (a removed limit = measurement
  recorded, not judged, DONE) (Y79).
- **Phase of a run:** profile `test_phase:` → else `--test-phase` /
  `TESTERKIT_TEST_PHASE` → else `development`; profile + a different flag =
  error; demotion to `development` (dirty git, mocks, automatic answers) stays,
  with no reason field (Y18 C6, Y50, Y75). `test_phase` is the name everywhere
  (bare `phase` would collide with `MeasurementFunction.PHASE`) (Y35).
- **Listing:** `testerkit sequences list [--test-phase]`,
  `testerkit profiles list [--test-phase] [--sequence]`,
  `testerkit profiles show <name> --sequence <id>` (resolved values with origin),
  with MCP tools and HTTP routes (Y18).

```yaml
# profiles/production.yaml  (illustrative)
test_phase: production
sequences: [buck]
fixture: buck_3v3_bench
stations: [bench]
params: {vin: 12.0}
steps:
  lid: {skip: true}
  temp_points/rail: {limits: {v_rail: null}}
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

**5.4 Names and units.** (Y24, Y25, Y72, Y99)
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
| `phases:` | repo-wide policy, once (Y93); exactly three keys per phase, below | Y44, Y91, Y98 |
| `dimensions:` | project condition names | Y99 |
| `units:` | project units | Y99 |

**Phase policy** (`phases: {<phase>: {...}}`; the run's phase selects it;
profiles can't loosen it) (Y93):

| Key | Values (default first) | Effect | Row |
|---|---|---|---|
| `calibration` | `warn` \| `required` | `required`: §7.10 | Y44 |
| `limits` | `required` \| `optional` | `required`: a `verify()` with no limit = error naming it; `optional`: recorded unjudged (DONE) | Y91 |
| `traceability` | `optional` \| `required` | `required`: unit serial + part number asked or reported; serialized fixture scanned; every measurement linked to the active part (`characteristic` or `uut_pin`) else that test FAILED naming it. `optional`: serials asked only if configured; link not checked | Y98 |

`--strict-traceability`, `verify_requires_limit` and phase `guardband_pct` /
`tur_min` are retired (Y98, Y91, Y82). No per-part or per-sequence policy (Y93).

**`dimensions:` / `units:`** — dicts keyed by name. A dimension has exactly one
of `unit:` or `values: [...]`, plus optional `synonyms: [...]` (no removal date
for project synonyms). A project unit declares `quantity:` from a closed shipped
list mapped one-to-one onto pint dimensionalities; no conversion factors and no
SI prefixes on project units. Load errors: a name/synonym colliding with any
shipped or project name; a project unit equal to a shipped unit or reading as
prefix + shipped unit (`mV`); a dimension's `unit:` that doesn't exist;
comparing two different project units. (Y99)
```yaml
dimensions: {load_current: {unit: A, synonyms: [iload]}, attenuator: {values: [mech, elec]}}
units: {LSB: {quantity: dimensionless}}
```

**`.testerkit/`** is TesterKit's own state folder (like `.git/`): written by
the tool through the store layer, git-ignored, not project configuration. It
holds `recent:` (§7.12). `machine_id` is the only machine-wide station fact;
no machine-wide station/bench file, no bench facts in `local.yaml` (names and
schema are per project) (Y33, Y62). See §12 for `data_dir`/server URL.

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
`driver`, `resource_name`, `mock`, `mock_config`, `description`; `type` may be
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
shadowing a shipped definition, = load error naming both sources (vary a
shipped one via a new id + `base:`) (Y64, Y56). **Definition roots:** any
directory holding kind-named folders — a project root, a Python package root,
TesterKit's package root; lookup is a union; the loader does not descend into
code subfolders (`observers/`, `discovery/`) (Y116).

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
   `identity_source: none` (the calibration gate stops production).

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
- Committing assets is the team's choice (git-ignore `assets/` to avoid
  setup-induced demotion) (Y62).

### 7.7 Roles are the aliases (Y46)

A test's role-named argument binds to the same-named station role (role
fixtures) — the intended simple path. A step re-points it with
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
- `serialized: true` (opt-in): `--fixture-serial` → env
  `TESTERKIT_FIXTURE_SERIAL` → prompt; asked only when the selected fixture is
  serialized and the phase requires traceability; never in development; never in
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

### 7.9 Setup and discovery (Y68, Y70, Y106, Y71)

- `testerkit station setup` (replaces `station init` and `station update`; not
  `testerkit setup`): scans every installed discovery plugin; asks only what a
  scan can't know (role names, which station, cal dates — skippable). Writes
  `stations/<id>.yaml`; `instruments/<id>.yaml` with `manufacturer`, `model`,
  `type` only when an answering model has no definition; `assets/<any>.yaml`
  only for per-asset facts. A re-run shows differences and writes only those
  after confirm.
- `testerkit station check` (replaces `station validate`): connect-time checks
  without tests. `testerkit fixture setup <id>`: same for an active fixture.
- `DiscoveryProtocol` gains class attribute `kind` = `instrument` (default) |
  `fixture`; no `unit` kind. Fixtures with instruments/controllers are an
  advanced tier; docs lead with station instruments + fixture wiring (Y70).
- Instrument definitions use optional `datasheet:` (path or URL): present =
  checked against it; absent = not checked; no verdict effect. `scaffold:` is
  retired (Y106).
- No config migration tool; old keys fail at load; a tool is a ROADMAP follow-on
  (Y71).

### 7.10 Calibration gate (Y44, Y84)

`phases.<phase>.calibration: required` covers every non-mocked station role
(shared multi-site roles included), all connected before step 1; stops on no
record, past due date, or an instrument-reported cal date conflicting with the
record; the error lists the roles. Profiles can't loosen it; no CLI override.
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
  `required_inputs` always. Auto-confirm never supplies an identity value.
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
`profiles/characterization.yaml`, `phases:` (`calibration: required` for
production). Nothing written to `assets/` or project `instruments/`; no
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
| `sequence_id`, `profile_id` | from `--sequence`/`default_sequence`, `--test-profile`/`default_profile`; empty on bare runs |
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

Dropped: `step_node_id`, `step_module`, `step_file`, `step_class`,
`step_function`. Unique key `(step_path, step_retry, vector_outer_index)`
unchanged.

### 8.3 Measurement columns (Y58, Y77)

`name`, `characteristic` (was `characteristic_id`), `instrument_role` (was
`instrument_name`), `instrument_channel`, `uut_pin`, `fixture_connection`,
`spec_ref`, `limit_low`, `limit_high`, `limit_comparator`. The instrument's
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
`source_method`) (Y102, Y113).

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
the unit's is `uut_resource_name` (Y57, Y101, Y102).

---

## 9. Deferred

**To the test-code pass (Y49):** typed connection values, `vectors.values()`,
scan/loop patterns, channel delivery, retiring `context.connections`, markers,
`pins`, `routes`, `fixture_manager`; interface type hints, mocks from the driver
class and the import-error rule (a stated hint with an unimportable driver =
load error on real hardware, listed unchecked under mocks, Y40); setpoint taken
from a characteristic in `params`; marker helpers (`testerkit_roles`,
`characteristic()`, `connection()`); the six binding-mixture errors; fixture
connections as test arguments; `verify(..., unit=)` units (Y72); `verify(str)`
typed text measurements (Y75); the vector preview / `profiles show` printing
mode and retry grain (Y47). Research kept in `.tmp/yaml-sweep/fable-asset-model.md`
§3A–3C′.

**ROADMAP Later:**
- Net driver-contention check (Y27, Y86).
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

**Open owner decisions: none.** (Y86, Y112, Y113–Y116). Unknowns that remain
are build-time checks:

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
| profile `tests:` | `steps:` dict | Y89 |
| profile `station_type:`, fixture `station_types`, `station_family` | `stations: [...]` | Y90, Y69, Y64 |
| profile `verify_requires_limit` | `phases.<p>.limits` | Y91 |
| `--strict-traceability` | `phases.<p>.traceability` | Y98 |
| phase `guardband_pct`, `tur_min`, `--guardband` | per-limit `guardband_pct` | Y82 |
| `--part` | `--uut-part-number` | Y31 |
| facet flags | `--test-profile`, `--test-phase` | Y17 |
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
| `testerkit station init` / `update` / `validate` | `station setup` / `station check` | Y68 |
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
| Y7, Y16, Y17, Y18 | §4 |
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
| Y44, Y84 | §7.10 |
| Y45, Y67, Y69, Y70, Y100, Y101 | §7.8 |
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
| Y81, Y82, Y91, Y93, Y98 | §5.2, §6 |
| Y83 | §8.5 |
| Y85, Y87 | §7.14, §10 |
| Y86 | §9 |
| Y88, Y89, Y95 | §3.3, §4 |
| Y90, Y92, Y97, Y104, Y105, Y110, Y111, Y114 | §4, §3.6, §7.1, §5.7 |
| Decisions-doc A/B/C/D/E rows, Asset 1–22, O/T/AD ids | mapped by the rows above; see the decisions doc's retirement table. AD12, AD15, AD16 and O5 E1/E2 have no row (§12) |
| Proposal D1–D14, Fable 1–15 | mapped in the decisions doc; superseded by this page except Proposal D6, D9, D11, D12 and Fable 8 (§12) |

---

## 12. Conflicts found

Where rows disagree or are silent. Not resolved here.

1. **Profile step-name matching across sequences.** Y88: a key matching steps
   in more than one scoped sequence = load error ("one profile per sequence").
   Y89: a name (no `/`) matches "that step wherever its sequence runs"; Y94
   requires only at least one match. No row says whether Y88's error survives.
2. **Serial prompting by phase.** Y32: other phases prompt the serial always.
   Y98: `traceability: optional` asks serials "only if configured"; `required`
   asks them. No row says which phases keep today's always-ask or what
   "configured" means (Y113 only says development needs no serial).
3. **Machine-local files.** Y9/Y33 give `.testerkit/local.yaml` a `data_dir`
   override and `~/.testerkit/config.yaml` a server URL and fallback data dir.
   Y62 removes only station/bench facts and says `machine_id` is the only
   machine-wide fact. Whether `data_dir`, server URL and the session-start
   banner (Y9) survive is not stated.
4. **Asset decisions with no row.** AD12 (exactly one connection per pin;
   Y69/Y100 cover only "role exists on the station"), AD15 (sites state only
   what differs; Y101 covers only `uut_resource_name` per site), AD16 (wiring
   check as an ordinary first step).
5. **Old O5 items.** E1 (validator-first release) and E2 (YAML reader) have no
   row; E3 is covered by Y36/Y76, E4 by Y71, E5 by Y41.
6. **Proposal D9 / D6.** The decisions doc says Proposal D6, D9, D11, D12 and
   Fable 8 stay open in `yaml-schema-proposals.md` §10, yet D9 maps to Y27
   (direction settled) and D6 to the advanced limit forms (Y81). Not reconciled
   in any row.
7. **Command-line tier of the override order.** Y79 ends the order with
   "command line", but no row lists which options override step/profile fields
   (only `--sequence`, `--test-profile`, `--test-phase`, `--mock-instruments`,
   `--auto-confirm`, identity inputs, `--fixture`, `--station` exist).
8. **CLI/MCP command names.** Y87 says CLI commands and MCP kinds follow the
   folder renames but no row lists the exact names.
