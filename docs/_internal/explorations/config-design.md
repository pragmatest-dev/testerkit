# TesterKit configuration — current design

**This page is the single current statement of the config redesign.** It
replaces the "Working model", "Open questions" and decision rows of
`sequences-and-yaml.md` (kept as history). Every older ID maps to a section
here in the retirement table at the end. Nothing below is built yet unless it
says *stays* (current behaviour kept); the code still has sidecars, facets,
profile `extends` and numpy-named generators.

**Scope of this pass (Y49):** YAML/config, data records and engine behaviour.
Test code keeps today's API; its simplification is a later pass (§8).

Status words: **Settled** (owner decided), **Open** (owner call pending),
**Deferred** (roadmap or later, not part of this redesign).

---

## 1. One page

```
FILES — each answers one question
 tests/*.py           HOW to measure. Reusable code; markers are its defaults.
 sequences/<id>.yaml  WHAT runs, in order. Steps (id + test or sequence call),
                      each with its own limits, params, sweeps, requires, on_fail.
 parts/<id>.yaml      The product's NUMBERS (characteristics, bands, pins).
 profiles/<n>.yaml    WHICH RUN: test_phase, fixture, station type, and
                      overrides addressed to step ids.
 fixtures/<id>.yaml   WIRING: product pin <-> station role, channel, route, per site.
 stations/<id>.yaml   EQUIPMENT: roles = aliases -> address. A station can be
                      a design that benches build on with `base:`.
 catalog/, instruments/   Optional: model specs; unit records (assets) with
                      serial + calibration.
 testerkit.yaml       Project defaults + phase policy + extra dimension names/units.
 .testerkit/ and ~/.testerkit/   Tool state, git-ignored: which bench this PC
                      is; per-role addresses; recent inputs. Never change a verdict.

ONE CHAIN
 step -> characteristic (part) -> pin -> connection (fixture) -> role (station) -> driver
 The profile picks fixture + station type; the PC's local file picks the station.

ONE OVERRIDE ORDER — later wins, values replace
 (assembled from Y13, Y15, Y21; grain and exceptions open — O10, O12)
 code default < sequence default < calling step < step < profile < command line
 Part files are never patched by sequences or profiles; a limit refers to
 them (Y15, Y21).

REFERENCE FORMS
 characteristic: rail_3v3            limit numbers come from the part
 {param: name}                       a value from the sequence's declared params
 {linear: {start, stop, count|step}} also logarithmic, repeat; same in Python
```

```yaml
# sequences/buck.yaml
steps:                    # `steps:` key name not yet decided (O18)
  - id: rail
    test: tests/test_rail.py::test_rail
    params: {vin: 5.0}
    sweeps:
      - load: {linear: {start: 0, stop: 1, count: 3}}
    limits: {v_rail: {characteristic: rail_3v3}}
# run:  pytest --sequence buck --test-profile production
```

---

## 2. Principles (apply to every section)

| ID | Principle |
|---|---|
| P1 | Every key works or is rejected; every mistake fails with file, field and the fix. Named exceptions that warn: unbound param (§3.4), synonym and near-synonym (§5.3), uncovered range in matching outside production (§5.2). Recorded, not warned: unchecked identity when nothing is declared (§6d). |
| P2 | Nothing typed twice. |
| P3 | One vocabulary, matching the data model and UI. |
| P4 | Simple first: each concept has a one-line form; complexity is opt-in (Y2). |
| P5 | **Code ⇔ config parity:** anything a marker expresses, YAML expresses the same way — same names, arguments, meaning (Y11). |
| P6 | Behaviour-changing information lives in file content; a filename or folder carries only what fails loudly when wrong (id, file kind) (Y10). |
| P7 | Specs and generators are keys and values only — no string grammars; generator arguments are always named (Y22, Y11). |
| P8 | Nothing flows by name between independently written tests; every value a test receives is bound by its own step (Y21). Station roles are the one named alias (§6d). |
| P9 | No automatic uncertainty: TesterKit adds no uncertainty, TUR or range logic the user didn't ask for; TUR and matching are opt-in (Y28). |

---

### What "simpler" means here (owner, 2026-11-16)

Judge every change by these five, not by counting features:

1. **Flat over nested** — read top to bottom (flat bands, flat profiles).
2. **Consolidated terminology** — one word per idea (`low`/`high`, `count`, one bound shape).
3. **Fewer lines** — measured on real files under the settled design.
4. **More readable** — measured by reading/writing tests, not asserted.
5. **Reused concepts** — one mechanism serves many places (`params`, `sweeps`, `{param:}`, the bound shape, the band list).

The scorecard measures these on today's real files vs the settled design.

**Implementation complexity is not a cost here** (owner, 2026-11-16: "I don't care if our implementation is more complicated. We're adding to support progressively simple to complicated user problems."). A capability is judged by the user's path, not the code: the simple problem must stay simple (nothing forced on it), and each harder problem gets an opt-in addition that reuses existing concepts.

## 3. Sequences — Settled

**3.1 File.** A sequence is `sequences/<id>.yaml`, a list of step instances,
run with `pytest --sequence <id>`. Not a pytest module, never generated at run
time. *Gated on the prototype in §10.* (A1, Y14)

**3.2 Step.** `id` (required, unique in the sequence, stable across code
refactors) plus either `test:` (a pytest node id; `package.module::name` for an
installed library — unproven) or `sequence:` (a call). A step carries today's
marker fields unchanged — `limits`, `params`, `sweeps`, `mocks`, `retry`,
`prompts`, `characteristics`, `connections` (wiring stays as it is; its
simplification is §8) — plus `requires`, `on_fail`, `gate`, and `roles`
(re-point a station role, §6d). (Y12, Y13, Y14, Y46, Y49)

**3.3 Classes are sequences written in code.** Class ⇔ sequence, method ⇔
step (`id` = method name), class markers ⇔ sequence fields. A class can't hold
two instances of one method — use YAML for that. Classes keep pytest's by-name
argument behaviour (one author). (Y13, Y21)

**3.4 Parameters.**
- `params:` on a step, a call, or a whole sequence; marker
  `@pytest.mark.testerkit_params(...)`. (Y13)
- A sequence's top-level `params:`, with defaults, is its interface. A caller may set only declared names. (Y21)
- A test argument gets a value only from its own step: a constant or
  `{param: name}`. An argument with no source and no code default is a load
  error; an unbound declared param or loop value is a warning. (Y21)
- The same name in `params` and `sweeps` at one level is an error; an unknown
  name is an error that lists the accepted names. (Y13)
- `{param: name}` can stand anywhere a value goes in `params:`/`sweeps:` —
  a generator argument (O7 proposes deferral), a list element, or a whole
  sweep list. Type-checked; never allowed in limits. (Y21)
- Open (prototype): overriding a test argument that has a code default needs a
  supported pytest route — pytest refuses to parametrize defaulted arguments.

**3.5 Sweeps.** (Y3, Y6, Y11, Y12, Y47)
- `sweeps` = the loop definition; vectors = the expanded rows. (Y3)
- `sweeps:` is a list of layers. Keys in one layer step together (equal
  lengths; a mismatch is an error naming both lengths); separate layers
  multiply, outer to inner. (Y6)
- Allowed on a test step, a sequence call, and a whole sequence. On a call,
  sweep keys must be the called sequence's declared params. (Y21)
- Retry applies per pass. (Y12)
- Values: a list, a generator, or `{param:}`. Generators, identical in Python
  and YAML, arguments always named:
  - `linear(start, stop, step=… | count=…)` — keyword-only; exactly one of
    step/count; both ends included; `count` ≥ 2 is the total; `step` is a
    positive size, direction comes from start/stop; a step that doesn't land
    on stop is a load error.
  - `logarithmic(start, stop, count=…)` — real values, both > 0, both ends.
  - `repeat(value, count)`.
  Arithmetic uses the typed decimals. `linspace`/`arange`/`logspace`/
  `geomspace`/`range`, the positional-list generator form
  (`{linspace: [a, b, n]}`) and `"start:stop:step"` strings are removed; old
  names error with the replacement. Plain lists (incl. numpy output inline)
  stay valid.
- References and generators resolve first; then the equal-length check and a
  vector-count preview (`vin(3) × load(2) = 6 vectors, outer: vin`).
- **Who walks the vectors** (existing behaviour, recorded): a test that takes
  `vectors` runs once and walks them itself; otherwise pytest makes one item
  per vector. There is no `loop:` key. (Y47)

**3.6 Flow control.** (Y8, Y19, Y20)
- `requires: [ids]` — running X also runs what X requires, transitively, in
  sequence order, in this run; it may name a sub-sequence call, which must
  pass whole. A failed requirement → X SKIPPED with the reason. Requiring a
  later step, a cycle, or a profile-skipped step = load error.
- `on_fail: continue` (default) | `stop`, at sequence, step or profile-by-id.
  `stop` = pytest `-x` (current step finishes, teardown runs, unstarted steps
  recorded not-started), after retries;
  inside a loop or call it ends the run unless the calling step says `continue`.
- `gate:` = operator prompt in the `PromptConfig` shape before a step; declined
  → run TERMINATED, cleanup runs.

**3.7 Sub-sequences.** A step calls another sequence (or class — a YAML step
calling a class: O7 proposes deferral) with `params:`
and optional `sweeps:`; data shows a group row with steps under it (decisions
doc B4); profiles address inner steps by path `call_id/step`. Built after the
prototype. (Y21)

**3.8 Bare pytest / IDE runs.** (Y21, Y29, Y30)
- A sequence applies with `--sequence`, or with no test paths and
  `default_sequence` set. Otherwise code defaults, always; TesterKit never
  picks a sequence step automatically. A missing sequence may become an
  error in `production` if operators misuse it (Y21).
- One friendly line per pytest session, at start, never per test, in every
  project — a tip, not a warning:
  `Running without a sequence.` and, when sequences exist,
  `Running without a sequence. Available: <ids> — use pytest --sequence <name>`.
- Bare runs **count toward Latest**, with `sequence_id` empty in the Latest
  key, so they never hide a sequenced run; the UI groups by sequence.

**3.9 Sidecars retire.** YAML limits for one test without a sequence = a
one-step sequence. No sidecar migration (no users); O5's migration item
excludes sidecars. (Y15)

---

## 4. Profiles — Settled

- **Files** `profiles/<name>.yaml`, flat; the name is only a name. (Y16)
- **Scope in the file:** `sequences: [...]`. With `steps:` the list is required
  and every step id must exist in each listed sequence. Without it, only
  non-step fields (`test_phase`, `fixture`, station type, default `on_fail`).
  (Y18; station type: Y16)
- **May:** change any step field; `skip: true` (SKIPPED with reason); override
  `on_fail`; set `test_phase`, fixture, station type. **May not:** add or
  reorder steps; skip a required step; use `markexpr`/`keyword`. Values
  replace; every target must exist. (Y18)
- **Selection:** `--sequence <id>` + `--test-profile <name>` (or
  `default_profile`). Facets and profile `extends` are gone. (Y7, Y17)
- **Phase of a run:** the profile's `test_phase:` → else `--test-phase`/
  `TESTERKIT_TEST_PHASE` → else `development`; profile + a different flag =
  error; today's demotion to `development` (dirty git, mocks) stays and the
  reason is recorded. Sequences carry no phase. `test_phase` is the name
  everywhere (run column, flag, env var, profile key): a bare `phase` would
  collide with `MeasurementFunction.PHASE`, so it is the one exception to the
  entity-prefix column pattern. The `phases:` policy block keeps its name.
  (Y18 C6, Y35)
- **Listing:** `testerkit sequences list [--test-phase]`, `testerkit profiles list
  [--test-phase] [--sequence]`, `testerkit profiles show <name> --sequence <id>`
  (resolved values with origin), with MCP tools and HTTP routes. (Y18 C5)

---

## 5. Specs and limits — Settled

**5.1 Shapes.** (Y22, Y24)
- Keys and numbers only.
- One bound shape for limits, `when:` conditions and instrument ranges:
  `{low, high, comparator, unit}`; `comparator` = the existing ATML/IEEE 1671
  codes (`Comparator` enum), default `GELE`; a one-sided code takes only its own
  bound (wrong side = error — today `{low: 5, comparator: LT}` passes every
  value). `min`/`max`/`above`/`below` give a did-you-mean error.
- Tolerance shape `{nominal, tolerance_pct | tolerance_abs}`.
- Tool output words each role: "limit 3.20 ≤ x ≤ 3.45 V", "applies when…",
  "range 1 mV to 750 V".
- Data columns `limit_low`/`limit_high`/`limit_comparator`; Cpk/metrics pages
  may label LSL/USL; `lower`/`upper` not used (Y24).

**5.2 Bands — covered subsets, no order.** (Y22, Y34)
```yaml
accuracy:
  pct_reading: 0.5                      # optional fallback
  bands:                                # order does not matter
    - {when: {frequency: {low: 1e6, high: 3e9, unit: Hz}}, pct_reading: 0.6}
    - {when: {frequency: {low: 1e8, high: 1e9, unit: Hz}, attenuator: mech}, pct_reading: 0.3}
```
- Each row is a box in condition space: a range is an interval with
  comparator edges, a value or list is a finite set, an unmentioned dimension
  is the whole axis.
- Overlapping rows must be nested: the row inside another (every dimension
  within the other's) wins. A partial overlap, or identical rows, is a load
  error naming the overlapping region and the fixes. Checked pairwise at load,
  exactly (standard units, decimals).
- Top-level values are the fallback; a row states only differing fields.
  Tools can print each row's effective region.
- Dense lists: one keyed row per line. No positional tables.
- Every `when:` value is a bound, a single value or a list (any-of).
- Every `when:` name used anywhere in the list needs a value source, even for
  rows that don't name it; units checked.
- Gaps allowed; a planned vector in a gap = load error; at run time = step
  ERRORED, never "no limit"; in instrument matching = "unspecified" (warning
  outside production, error in production).

**5.3 Names and units.** (Y24, Y25)
- Shipped dimension list seeded from `ConditionKey` + catalog names; one unit
  or value list per name; one data file generates the Python enum, schema enum
  and docs table. Projects/companies add names and synonyms under
  `dimensions:`; can't redefine shipped names. Each dimension declares a
  quantity (Y25).
- Names close to a shipped name get a did-you-mean warning (e.g. `freq` →
  `frequency`) (Y24).
- Synonyms (each carrying a removal date, Y25) load with a warning + autofix (error in CI) (autofix/CI mode: O7
  proposes deferral); data always stores the standard name; one synonym → two
  names = error.
- Units: one case-sensitive symbol each, with a quantity; SI prefixes; a small
  closed list of typographic variants (`Ω`, `°C`, `µ`, l/L); no ambiguous
  aliases (no `C`, no `sec`). Compatible units convert; dB/dBm don't without a
  reference. Incompatible units = error; projects may add units with a
  quantity, not redefine or alias them. Conversion via pint if its import time
  passes, else a prefix table (pint: O7 proposes deferral).
- Test arguments and sequence params may use any names; standard names matter
  only where two files must agree (`when:` keys, part ↔ instrument).

**5.4 Direction.** `direction` stays on parts and instruments, each from its own
file's perspective; matching inverts it. Apply vs measure comes from step usage
(limit → measured; setpoint → applied). Electrical rule: per net at most one
active driver; receivers unlimited; two drivers only through a declared switch.
The load check on it: O7 proposes deferral. (Y27)

**5.5 Advanced limit forms** (`expr`, `lookup`, `steps`, `callable`) stay and get
wired (today `expr`/`lookup`/`steps` are declared but not resolved), opt-in. (Y2)

**5.6 Families.** Part and catalog `base:` stay. (Y7) The merge grain is not
decided; the grain is open (row O3 in §9).

---

## 6. Environment — Settled

- **Profile** picks fixture and station type (§4; key: ST). (Y16, Y18)
- **Phase policy** in `testerkit.yaml`:
  `phases: {production: {guardband_pct: 5, calibration: required}}`; the run's
  phase selects it; profiles can't loosen it; `--guardband` may only tighten.
  `calibration` is §6e. (Y26, Y28, Y44)
- **No automatic uncertainty.** Range is an ordinary param/condition. TUR and
  instrument matching stay opt-in (`testerkit match` — today only the MCP tool
  `testerkit_match`; CLI not built). (Y28)
- **Machine-local files**, git-ignored, never verdict-changing, listed in a
  session-start banner: `~/.testerkit/config.yaml` (which bench this PC is,
  server URL, fallback data dir) and `.testerkit/local.yaml` (non-discoverable
  per-role addresses, `data_dir` override, recent inputs). Of a station
  role's keys they override only the address — never `instrument_id:` or
  `serial:`. (Y9, Y33, Y39)
  `mock_instruments` leaves `testerkit.yaml` and becomes a run mode (CLI flag
  or `pytest.ini`) (decisions doc A4; Y9 does not restate this item — owner
  to confirm A4 was adopted whole).
- **`.testerkit/` is TesterKit's own state folder** (like `.git/`): written by
  the tool through the store layer, git-ignored, not project configuration;
  `local.yaml` is tool state, not a hand-maintained file. (Y33)
- **File kinds by folder**, not filename suffix. (Y10)

---

## 6a. Part identity — Settled (Y31)

- The unit's `--uut-part-number` (+ `--uut-revision`) is the only selector; the spec file is looked up from them (case-insensitive part number, then revision). `--part` is removed.
- A part file's part number is `part_number:` else its `id`; `revision:` limits it to that revision, absent = all revisions.
- One part file and nothing given → used, with a session line. Several → error in development, prompt in other phases.
- Duplicate (part number, revision) = load error; a broken part file = error, not skipped.
- Run records the part file's spelling of the part number; multi-site = one part number + revision per session, one serial per site.
- The operator UI runner passes the part number, not `--part=<id>`.
- No `default_part` key.

## 6b. Prompts and recent inputs — Settled (Y32, Y33)

- Identity values resolve once at session start: flag → env → prompt, one prompt path (terminal or UI dialog).
- Development never prompts (missing = error listing choices). Other phases: serial always (one per site); part number / revision only when ambiguous; anything in `required_inputs` always. Auto-confirm never supplies an identity value.
- Order: operator, part number, revision, lot, other inputs, serial last. Headless: flag/env or an error naming both.
- Prompts offer the last 3 values per field (newest first) + "Enter new" (never serials), stored as `recent:` in `.testerkit/local.yaml`, read only when a prompt shows; no expiry key. The UI shows the same as a dropdown.

## 6c. Asset model — Settled

Each kind has a class (the reusable definition), an instance (one real
thing) and a mapping (how a run finds the instance). (Y37–Y46)

| Kind | Class | Instance | Mapping |
|---|---|---|---|
| Part | part file (part number, revision) | unit, by serial | `--uut-part-number`/`--uut-revision` find the file (Y31) |
| Instrument | catalog model | asset record: model + serial, options, calibration (optional) | role address answers `*IDN?`; model + serial find the asset (Y38) |
| Station | station file used as a design (`base:`) | bench file: addresses and bench facts | the PC's local file picks the bench; profile picks the design (Y16, Y37; key name: ST in §9) |
| Fixture | fixture file (wiring per pin and site) | fixture serial, if `serialized: true` | profile picks the fixture; `--fixture-serial` names the unit (Y45) |

Class/instance/mapping per kind is a summary of the rows cited; the rows
below are the rules.

## 6d. Stations, instruments and roles — Settled

- **Station designs (Y37).** One station schema. A bench names its design
  with `base:` and adds only bench facts (addresses). `stations/types/`,
  `StationType` and `validate_station_against_type` go. A station without
  `base:` is its own design. Same `base:` inheritance as parts and catalog.
  Role `type:` stays (`switch` changes behaviour; matching reads it).
- **Station says where, instrument says who (Y38).** Station roles are
  aliases mapping role → address, with no asset reference. At connect, what
  answers reports manufacturer/model/serial, which finds the asset record
  (model + serial). Asset records hold only the class pointer (manufacturer +
  model → catalog), serial and unit facts (options, calibration);
  `resource`, `driver`, `protocol`, `catalog_ref` leave them. The role-name
  join is removed everywhere. Two identical models with neither address nor
  serial pinned = session-start error. Asset records are optional.
- **Role keys (Y39, Y43).** `instrument_id:` (a catalog id; was `catalog_ref`)
  says which kind of instrument belongs in the role, written on the station
  design. `serial:` pins one exact unit, written on the bench file, used only
  where the address can't identify the unit or one unit is required.
- **Driver (Y40).** `driver:` is optional on both: the catalog model gives the
  default class; a role may override it; a bench with no catalog entry writes
  it on the role only. Resolution: role → catalog default. (The import-error
  rule for interface hints is in §8.)
- **Identity mismatch stops the run, every phase (Y41).** Compared: model
  (via the catalog entry) and the pinned `serial:` if any; manufacturer is
  recorded, never compared. Nothing declared → recorded `unchecked`. The
  session-start error names role, expected, found, address and fix. In
  development, edit the file locally to try another instrument.
- **Roles are the aliases (Y46).** A test's role-named argument binds to the
  same-named station role (role fixtures); this is the intended simple path.
  A step re-points it with `roles: {<test role name>: <station role>}`,
  checked at load (target role exists, test uses that name); role fixtures
  and `instrument("…")` both honour it. Lets one library test run against two
  identical meters as two steps.

```yaml
# stations/two-meters.yaml  (design; role key `instruments:` as today)
instruments:
  dmm:  {type: dmm, instrument_id: example-dmm-model}
  dmm2: {type: dmm, instrument_id: example-dmm-model}
# stations/bench-a.yaml
base: two-meters
instruments:
  dmm:  {resource: "USB0::...::A"}                      # bench: addresses
  dmm2: {resource: "USB0::...::B", serial: "MY123"}     # serial only if needed
# sequence step
- {id: rail_b, test: tests/test_rail.py::test_rail, roles: {dmm: dmm2}}
```

**Run record entries (Y42, Y43).** One instrument entry per role, derived as
a field-level cascade: both events (run start = declared catalog → role →
asset; connect = live `*IDN?` + asset by live serial) stay in the append-only
log; the run row's `instruments[]` takes each field's latest non-empty value.
State `declared` → `observed`; a run that stops before connect keeps the
declared entry. Each entry has `instrument_id` (the catalog id; today the
field wrongly holds the role name), `identity_source` and `cal_source`, both
`instrument | config | none` (`config` = from configuration/records, local or
cloud). No `asset_id`. Existing `manufacturer`, `model`, `serial_number`,
`cal_*` stay. Identity-check detail goes in the existing, never-emitted
`IdentityVerified` event. Additive within the schema epoch; null-fill across
old/new parquet to be verified before building.

## 6e. Calibration gate and fixture serial — Settled

- **Calibration (Y44).** `phases: {<phase>: {calibration: warn | required}}`,
  default `warn`. `required` covers every non-mocked station role (shared
  multi-site roles included), all connected before step 1; stops on no
  record, past due date, or an instrument-reported cal date conflicting with
  the record; the error lists the roles. Profiles can't loosen it; no CLI
  override. Workaround = a committed policy change (visible in git) or a
  local edit, which dirties git and demotes the run to `development`.
- **Fixture serial (Y45).** Opt-in per fixture file: `serialized: true`.
  Typed input `--fixture-serial` → env → prompt (same rules as the unit
  serial); asked only when the selected fixture is serialized and never in
  development; never in the recent list. New `RunStarted` field + run column
  `fixture_serial_number` beside `fixture_id`. Not a `required_inputs` entry.
  Reading a fixture ID is an ordinary step that checks it equals the entered
  serial.

## 6f. Switch protection — Settled (Y48)

Engine behaviour; 16 tests first (5 characterize today, 11 prove the rule).
- A closed route is owned per channel, across processes, from just before
  close to just after open. Key = (switch address, channel), never role name.
- A route takes all its channels in sorted order, all or nothing; a conflict
  waits, then errors naming the owner (pid, station, site, connection, since).
- A short per-switch command gate serializes `close_channels`/`open_channels`/
  `open_all` (not held while measuring).
- Switch-wide use (`open_all`, or a test taking the switch's role fixture)
  only when no other process owns a channel on that switch.
- Teardown opens only this process's own routes, never `open_all`.
- Crash: the lock self-frees, the channel is recorded as orphaned, the next
  acquirer opens it first, a new session opens orphans at start; recovery
  never uses `open_all`.
- The routed instrument stays covered by its step reservation (keyed by
  address); a route may close only while the step holds it.
- Limits: only `open_all`/role-fixture use is gated (driver-internal resets
  aren't); single PC; orphan recovery could open a power-holding relay.

## 7. Run records — Settled in part

- Each run records `test_phase` and the demotion reason. (Y17, Y18, Y35)
- Columns `sequence_id` and `profile_id`, named like `fixture_id`/`station_id`,
  filled from `--sequence`/`default_sequence` and `--test-profile`/
  `default_profile`; empty on bare runs; the Latest key includes
  `sequence_id`. Flags use hyphens, columns underscores. A CLI flag may be a
  shortened form of its column (`--uut-serial` → `uut_serial_number`,
  `--operator` → `operator_id`). (Y29, Y36)
- `fixture_serial_number` (§6e) and per-role instrument entries (§6d).
- Step instances get their own identity (prototype item 1). *Open:* new
  `step_id` column vs reusing `step_path` (O5).
- Params and loop values are recorded as conditions on every measurement in
  the call or loop (Y12, Y21; name: O13). **Naming note:** the
  diary says "inputs" (Y13) and "conditions" (Y21); the data model has
  `inputs`/`outputs` (O13).

---

## 8. Deferred to the test-code pass (Y49)

Owner: tackle test code holistically, after config, not piecemeal. This pass
leaves test code's API as is: a step carries today's marker fields
(`characteristics:`, `connections:`), and tests keep the `context.connections`
loop. Research is kept in `.tmp/yaml-sweep/fable-asset-model.md` §3A–3C′.

Moved:
- Asset decisions 10, 11, 13: typed connection values, `vectors.values()`,
  scan/loop patterns, channel delivery, retiring `context.connections`,
  markers, `pins`, `routes` and `fixture_manager`.
- Asset decisions 17, 18, 20.
- The hint part of asset decision 19: interface type hints, mocks from the
  driver class, and the import-error rule (Y40 D19): when a test states an
  interface hint and the bound driver can't be imported, a load error on real
  hardware (not a warning or raw-VISA fallback); under mocks the binding is
  listed unchecked.
- Setpoint taken from a characteristic in `params` (old O17, first half),
  tied to the deferred connection values.
- New marker helpers: `testerkit_roles`, `characteristic()`, `connection()`.
- The six binding-mixture errors (Y47's guardrails).
- Fixture connections as test arguments (`{connection: name}`, old O4).
  Owner requirement: test code names no vendor, model or channel, and a test
  written against a HAL learns its instrument at run time. Adapt only if it
  becomes the single way a step binds wiring, the connection supplies its own
  characteristic, and the bound object carries the driver. Old T1, T2, T4
  travel with it; T3 is the config question in §9.
- The vector preview and `profiles show` printing the mode and retry grain
  per step (Y47).

Stays in this pass: step `roles:` (Y46), switch protection (Y48), and all
other config decisions above. Y47 only records existing behaviour (§3.5).

---

## 9. Open — owner calls pending

**Asset decisions** (still in this pass):

| ID | Question |
|---|---|
| AD12 | Exactly one connection per pin, and the role exists on the station. |
| AD14 | Fixture `instrument:` → `role:` (source pick ties it to decision 10, now §8). |
| AD15 | Sites state only what differs (`yaml-schema-proposals.md` P4.1). |
| AD16 | Wiring check = an ordinary first step. |
| AD22 | Folder layout: `catalog/` (definitions) + `assets/` (instances) with kind subfolders, vs by kind; at minimum, whether asset records stay in `instruments/` (original asset decision 22: keep; see N1). Owner, 2026-11-17 (parked): can't decide now. |

**Config decisions:**

| ID | Question | Recommendation |
|---|---|---|
| O3 | `base:` merge grain (doc A7); also whether station roles merge per role (§6d) | Merge characteristics/pins/station roles by name; `name: null` removes. |
| T3 | May a profile set a sequence's top-level params? (a hole in Y18/Y21; Y21's cascade already lists profile) | Open. |
| ST | How a profile names a station design now that station types are station files with `base:` (Y37) | Keep the key names (`station_type:` in profiles, `station_types:` in fixtures); the value is a station design id. |
| O5 | Validator-first release (E1), YAML reader (E2), step key + resolved-config record (E3; `sequence_id`/`profile_id` columns are settled, Y36), migration (E4), expected-vs-found instruments (E5) | As in the decisions doc §E. |
| O6 | Cut: `tur_min` key, reserved `{setting:}` form | Cut — no requirement served. |
| O7 | Defer (reopens settled Y13/Y21/Y25/Y27 scope): net driver-contention check (Y27), synonym autofix/CI mode (Y25), pint (Y25), YAML steps calling classes (Y13), `{param:}` inside generator args (Y21) | Recommendation: defer to after the first sequence release. |
| O8 | (reopens Y20's `gate:` key) Home of `gate:` — separate key (Y20, `PromptConfig` shape) or an entry in `prompts` | Reuse the `prompts` shape; one home. |
| O10 | Override grain | "Values replace" at one measurement's limit; state it once. |
| O11 | First-week path | `testerkit init` writes a one-step sequence + `default_sequence`; the missing-limit error names the sequence and the command. |
| O12 | "One override rule" vs its exceptions | State the order once with named exceptions: tighter guardband wins; bands innermost-wins; `base:` merge; local files. |
| O13 | Run-record name for params and loop values: `inputs` (data model) vs "inputs" (Y13) / "conditions" (Y21) | Recommendation: use `inputs`. |
| O14 | Is an unknown unit (`counts`, `LSB`, `%`) an error? | Open. |
| O15 | The `steps` limit form still uses `below:`, which Y22 retires | Rewrite it with the bound shape, or fold `steps`/`lookup` into bands (reopens Y2). |
| O16 | May a per-limit `guardband_pct` loosen the phase policy? | Open (or fold into O12). |
| O18 | Key name for the step list (`steps:`) | Open. |
| O19 | Vocabulary cleanup: fixture connection `instrument:` holds a role name (see AD14); reference spelling (`characteristic:` vs `*_id` vs one-key maps); UUT/DUT/part; fixture connection key + `name:` typed twice | See cohesion review §2.5. |

**Naming items:**

| ID | Item |
|---|---|
| N1 | Local `uut_*` vs cloud "unit"; the local `instruments/` folder holds assets (Y43). |
| N2 | Event field `serial` vs run column `serial_number`. |

**Resolved or moved from the earlier list:** O1 → §6d (Y37); O2 → §6d (Y38);
O4 → §8 (Y49), its T3 → §9; O9 → §4 (Y35); O17 → §8 (setpoint half);
switching location → Deferred with D11 (Y27, Y28); switch protection → §6f
(Y48). O3 stays open (§9).

**Deferred (roadmap Later):** measurement uncertainty & signal path, including
paired heads (power sensors, probes, preamps) — derived from each
measurement's recorded route, nothing in sequences or tests. Also deferred:
an always-run cleanup step (`always: true`, Y20); the friend's all-of / absent
keyed forms (Y22); where switching is declared (Y27; designed with D11, now
roadmap Later).

**Outside this redesign**, still open in `yaml-schema-proposals.md` §10:
Proposal D6, D9, D11, D12; Fable 8.

---

## 10. Prototype gate (before building on §3)

1. Two instances of one test record as two steps (not a retry).
2. `params` overrides a test argument that has a code default, via a supported
   pytest route.
3. A step runs a test from an installed package.

(The former item 4, a connection bound as an argument, moved with O4 to §8.)
Start from the unmerged `feat/sequence-hierarchy` branch as reference code.

---

## 11. Retirement table

| Old ID | Now |
|---|---|
| S1, S2 | §3.1, §3.2 (tests reusable; step instances) |
| S3 | §4 (profiles override the sequence) |
| Y1, Y4, Y5 | Context; Y4 narrowed by Y22 (keys only; friend's model kept via sparse bands, §5.2) |
| Y2 | P4, §5.5 |
| Y3, Y6 | §3.5 |
| Y7 | §4 (no profile `extends`), §5.6 |
| Y8, Y19 | §3.6 |
| Y9 | §6 |
| Y10 | P6, §6 |
| Y11 | P5, §3.5 |
| Y12 | §3.2, §3.5, §3.7 — its by-name flow is **retired** by Y21 / P8 |
| Y13 | §3.3, §3.4 |
| Y14 | §3.1, §10 |
| Y15 | §3.9 |
| Y16, Y17, Y18 | §4 |
| Y20 | §3.6; always-run cleanup → Deferred |
| Y21 | P8, §3.4, §3.7, §3.8 |
| Y22 | §5.1, §5.2 |
| Y23 | First-match rule **replaced** by Y34 (covered subsets); its flat sparse list, fallback and gap rules stand — §5.2 |
| Y24 | §5.1, §5.3 — its dimension-name "no aliases" is **retired** by Y25 (`min`/`max` stay rejected, §5.1) |
| Y25 | §5.3 |
| Y26 | §6; its `tur_min` check retired by Y28; the key itself is O6; signal-path item → Deferred |
| Y27 | §5.4 (incl. electrical rule); net check → O7; setpoint reference → §8 |
| Y28 | P9, §6, Deferred; withdraws D7 and D11 |
| Y29, Y30 | §3.8 |
| Y31 | §6a |
| Y32, Y33 | §6b, §6 (`.testerkit/`) |
| Y34 | §5.2 |
| Y35 | §4, §7 |
| Y36 | §7 |
| Y37, Y38, Y39 | §6c, §6d |
| Y40 | §6d (driver location); its D19 part → §8 (Y49) |
| Y41, Y42, Y43 | §6d; Y43 naming item → N1 |
| Y44, Y45 | §6e (and §6 phase policy) |
| Y46 | §3.2, §6d |
| Y47 | §3.5 (existing behaviour only); guardrails → §8 |
| Y48 | §6f |
| Y49 | §8 and the scope line at the top |
| Doc A1 / A2 / A4 / A6 | §3.1 / §3.9 / §6 / §6 |
| Doc A3 / A5 | §6d (Y37 / Y38) |
| Doc A7 | O3 (§9); §5.6 |
| Doc B1 / B2 / B3 / B4 / B5 / B6 | §3.4 / §3.6 / §3.6 / §3.7 / §3.8 / §3.1 (name "sequence", used by Y12/Y14) |
| Doc C1–C5 | §4 |
| Doc C6 | §4 (key is `test_phase`, Y35) |
| Doc D1, D3, D5 | §5.1 / §5.1 / §5.2 |
| Doc D2 | §5.2 (replaced by covered subsets, Y34) |
| Doc D4, D10 | §5.3 |
| Doc D6 | §5.5 |
| Doc D7 | Withdrawn (Y28) |
| Doc D8 | §6 |
| Doc D9 | §5.4 |
| Doc D11 | Withdrawn from this pass (Y28); Deferred (roadmap Later) |
| Doc E1, E2, E4, E5 | O5 |
| Doc E3 | §7 (`sequence_id`, `profile_id`, Y36); rest in O5 |
| Asset 1 | §6d (Y37) |
| Asset 2 | §6d (Y38) |
| Asset 3 | §6d (Y38, Y39) |
| Asset 4, 5, 6 | §6d (Y41, Y42, Y43) |
| Asset 7, 8 | §6e (Y44, Y45) |
| Asset 9 | §6d (Y46) |
| Asset 10, 11, 13, 17, 18, 20 | §8 (Y49) |
| Asset 12, 14, 15, 16, 22 | §9 (AD12, AD14, AD15, AD16, AD22) |
| Asset 19 | §8 (Y40 D19, moved by Y49) |
| Asset 21 | Replaced by Y46 → §6d |
| Proposal D1–D14 (`yaml-schema-proposals.md` §10) | Mapped in the decisions doc's retirement table; superseded by this page, except items the decisions doc marks "not here" (Proposal D6, D9, D11, D12; Fable 8), which stay open in `yaml-schema-proposals.md` §10 |
| Fable decisions 1–15 | Mapped in the decisions doc's retirement table; superseded by this page |
