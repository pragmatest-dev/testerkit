# Config redesign: before and after

Illustration of the decided redesign. Nothing here is a new decision. Source of
truth: the decision log `sequences-and-yaml.md` (rows Y1–Y137; later rows win)
and `config-design.md` (through Y137). Where the log is silent or two rows
disagree, the example stops and the gap is listed in section 6 (none remain).
Section 3.11 "Selection, start to finish" shows the Y96 session lines.

## 1. How to read this

- **Before** = a real file or model as the code reads it today (path cited).
  Where no real file exists, the block says "constructed from the model" and
  names the model.
- **After** = the same thing under the decided design. Every key cites a Y row.
- "Test-code changes are deferred" (Y49): tests keep today's API. Markers and
  `context.connections` are untouched; they appear only where config parity needs.
- Example values (serials, hostnames, resource names, definition ids) are
  illustrative. Key names are the decided ones.
- `(implied)` = the row decides the pattern but not this exact name.

---

## 2. Complete rename table

Columns: old → new, kind, decision row, note. "removed" = retired.
"← new" = an addition with no old name.

### 2.1 Folders and file kinds

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `catalog/` → `instruments/` | folder | Y59 | holds instrument definitions |
| `instruments/<role>.yaml` (asset files) → `assets/<any>.yaml` | folder | Y59, Y65 | one file per physical copy; file name free |
| `src/testerkit/catalog/generic/*.yaml` → `src/testerkit/instruments/*.yaml` | folder | Y116 | `catalog/` and `generic/` gone; `generic_` file prefix stays; Python imports unchanged (`from testerkit.instruments.base import Instrument`); wheel must include the YAML |
| definition-root convention: any directory holding kind-named folders (`instruments/`, `parts/`, `fixtures/`, `stations/`) — project root, Python package root, TesterKit's package root | convention | Y116, Y171 | lookup = union (project + registered packages); TesterKit's package root is a copy source for the generic templates, not a lookup root (Y171); duplicate id anywhere = load error naming both sources (Y64); loader does not descend into code subfolders (`observers/`, `discovery/`) |
| part `pins:` entry `name:` → `designator:` | key | Y114 | the board's pin designator ("J1.1", "TP5"); the dict key stays the logical pin name |
| part `pins:` entry `role:` → `type:` | key | Y114 | `signal\|ground\|power\|reference` (`PinRole`); type = category (Y56, Y60) |
| ← new `instruments[].connected: true\|false` (run entry) | nested field | Y115 | Y42's declared → observed state; independent of `identity_source`; run that stops before connect keeps the entry with `false` |
| event `RunStarted` `part_id`/`station_id`/`fixture_id` → `part_definition`/`station_definition`/`fixture_definition`; `station_type` dropped | event field | Y113 (Y64) | |
| event `RunStarted` ← new `fixture_serial_number` | event field | Y45 | Y45: "new `RunStarted` field + run column" |
| event `RunStarted` ← new `station_serial_number`, `sequence_id`, `profile_id`, `uut_identity_source`, `station_manufacturer`, `station_model`, `fixture_manufacturer`, `fixture_model` | event field | Y64, Y36, Y108, Y66 (implied) | the run columns of 2.10 are filled from the start event; the log names the columns, not the event fields |
| event `InstrumentDisconnected` / `CalibrationWarning` `instrument_id` → follow the instrument entry (`role`, `definition`, `serial_number`) | event field | Y113 | |
| step events: code-identity fields (`node_id`, `file`, `module`, `class_name`, `function`) dropped; carry `step_type` / `step_target` | event field | Y113 (Y76) | |
| events `VectorStarted` / `VectorEnded` `node_id` → `step_target`; `StepsDiscovered` item keys: `node_id` → `step_target`, `file` / `module` / `class_name` / `function` dropped | event field | Y134 (3) (Y113) | same rule as the step events above |
| starter `pyproject.toml` `addopts`: `--station` and `--uut-serial` removed | key | Y113 (Y96, Y98) | one station used automatically; development needs no serial |
| env `TESTERKIT_UUT_RESOURCE` → `TESTERKIT_UUT_RESOURCE_NAME` | env | Y113 (Y87, Y101) | set per site by `execution/site_runner.py` |
| `stations/types/` → removed | folder | Y37 | a design is a station file; benches use `base:` |
| `tests/<module>.yaml` sidecar → removed | file kind | Y15 | replaced by a (one-step) sequence |
| ← new `sequences/<id>.yaml` | file kind | Y14 | `pytest --sequence <id>` |
| ← new `assets/` for fixture and station copies | folder | Y59 | one folder, three kinds |
| profile `extends:` and family profiles → removed | key | Y7 | shared part moves into the sequence step |
| profile `facets:` → removed | key | Y17 | |
| `~/.testerkit/config.yaml` station setting and `.testerkit/local.yaml` bench facts (which station, resource names) → removed | file | Y62 | never built; bench facts live in project files |
| `.testerkit/local.yaml` `data_dir` override; `~/.testerkit/config.yaml` server URL, fallback data dir, session-start banner → stay | file | Y117 | machine/tool state other than bench facts survives Y62 |
| `id:` key on every definition (part, catalog entry, fixture, station) → removed | key | Y64 | file name is the id; duplicates = load error |
| subfolders inside a kind folder ← new (free) | layout | Y59 | id = file name, unique per kind |

### 2.2 `testerkit.yaml`

| Old → New | Kind | Row | Note |
|---|---|---|---|
| ← new `default_sequence` | key | Y21, Y85 | applies when no test paths are given |
| ← new `phases.<phase>.require: [...]`, a list of requirements from `unit_serial_recorded`, `fixture_serial_recorded`, `instruments_in_calibration`, `measurements_linked_to_spec`, `verify_limit_configured` | key | Y124 (amends Y44, Y91, Y98; Y93) | repo-wide, once in `testerkit.yaml`; unknown entry = load error; `guardband_pct` and `tur_min` added by Y26 then dropped by Y82 |
| phase keys `calibration`, `limits`, `traceability` and values `warn`/`required`/`optional` → retired | key | Y124 | replaced by the `require:` list above |
| shipped defaults: `development: [verify_limit_configured]`, `characterization: [unit_serial_recorded]`, any other phase name: `[unit_serial_recorded, verify_limit_configured]` | default | Y124 | writing a list replaces the built-in one for that phase; the banner names any built-in requirement the written list leaves out |
| ← new `dimensions:` (dict by name; exactly one of `unit:` / `values:`) | key | Y99, Y24 | project-added condition names; `synonyms:` dropped and condition names are free (Y168); where a unit or allowed values come from is "where the value is declared" (Y168) |
| ← new `units:` (dict by name; `quantity:` from a closed shipped list) | key | Y99, Y72 | no conversion factors, no prefixes |
| `mock_instruments` stays; profiles may also set it | key | Y73 | whole-run order in Y73 |
| `default_profile`, `default_fixture`, `required_inputs` stay | key | Y17, Y67, Y32 | |
| `default_station` stays | key | Y96 | `models/project.py:115` |

### 2.3 Sequence, step, params, sweeps

| Old → New | Kind | Row | Note |
|---|---|---|---|
| sidecar `tests:` tree keyed by test name → `steps:` list | key | Y14, Y51 | |
| step key `id:` → `name:` | key | Y76 (amends Y12, Y51) | author-written identifier = name |
| ← new `test:` \| `sequence:` \| `prompt:` (exactly one) | key | Y12, Y75 | `test:` = pytest node id |
| ← new `requires: [names]` | key | Y8, Y19, Y76 | |
| ← new `on_fail: continue\|stop` | key | Y20, Y75 | one default for every step type |
| `gate:` → removed | key | Y75 | replaced by a `prompt:` step |
| `expect:` → removed | key | Y75 | replaced by singular `limit:` inside the prompt |
| ← new `params:` (step/call/sequence) | key | Y13, Y21, Y54 | top-level `params:` = the sequence interface |
| ← new `{param: name}` | reference | Y21, Y55 | five uses, incl. generator arguments |
| ← new `{output: step_name}` | reference | Y75 | implies `requires:` |
| ← new `roles: {<test role>: <station role>}` on a step | key | Y46, Y60 | old dormant key was `aliases:`; target is the sequence's own role name, profile `roles:` maps to station roles (Y156) |
| `sweeps:` keeps its name; allowed on test step, call, whole sequence | key | Y3, Y6, Y12 | |
| `{linspace: [a, b, n]}` → `{linear: {start, stop, count}}` | generator | Y11 | |
| `{arange: [a, b, s]}` → `{linear: {start, stop, step}}` | generator | Y11 | both ends included; non-landing step = load error |
| `{logspace: ...}`, `{geomspace: ...}` → `{logarithmic: {start, stop, count}}` | generator | Y11 | real values, not exponents |
| `repeat` → `{repeat: {value, count}}` (named args) | generator | Y11 | |
| YAML `range`, positional-list form, `"a:b:c"` strings → removed | generator | Y11 | old names error with the replacement |
| `testerkit_sweeps` etc. existing markers unchanged | marker | Y49 | test-code pass later |
| ← new marker `@pytest.mark.testerkit_params(...)` | marker | Y13 | code form of step `params:` |
| ← new marker `@pytest.mark.testerkit_auto_answers(...)` | marker | Y112 (after Y49) | code form of test-step `auto_answers:` |
| Python generators `from testerkit import linspace, arange, logspace, geomspace` → `linear`/`logarithmic`/`repeat` in test code | generator | Y11, Y117 | un-deferred by Y165: the Python helpers match the YAML exactly (`linear(start=, stop=, step= \| count=)`, `logarithmic(start=, stop=, count=)`, `repeat(value=, count=)`), built with the L9 cleanup |
| ← new `description:` on a step (free text) | key | Y110 | never referenced; shown in UI/reports; no run column |
| ← new sequence top-level `limits`, `retry`, `prompts`, `mocks`, `marks` (defaults for its test steps) | key | Y111, Y129 | keyed maps merge by key (Y78/Y79); a call step does not carry these fields (Y161) |
| ← new prompt step `auto_answer: <value>` | key | Y112 | CI stand-in |
| ← new test step `auto_answers: {<prompt name>: <value>}` | key | Y112 | plural dict; may be a sequence default (Y111) |
| per-step (and sequence-default) `runner.markers` → top-level `marks:` (list of single-key plugin marks) | key | Y92, Y128, Y129 | pytest's word for applying marks; plugin marks only (e.g. `[{timeout: 600}]`); a TesterKit mark (`testerkit_*`) = load error pointing to the real key, `parametrize` = load error pointing to `sweeps:`; documented only under reference "escape hatches", never in examples (Y128) |
| config `marks:` are prepended; `profile show` lists effective marks | rule | Y131 | for single-valued marks (`timeout`, `flaky`) config beats the code's decorators (today config appends, so code wins, contradicting Y79); accumulating marks (`usefixtures`, `filterwarnings`) add up; config vs config: the list replaces whole across sequence default → step → profile |
| step names: identifier-style, unique per level, no `/` | rule | Y88, Y89, Y110 | `description:` carries readable text |
| step `requires:` / `{output:}` resolve as local names, nearest level outward | rule | Y88 | never into another group's children |
| duplicate map keys in any YAML = load error naming file, line, key | rule | Y88, Y89 | today PyYAML keeps the last silently |
| no `name:` inside a dict entry (`params`, `limits`, `prompts`, `characteristics`, `pins`, `connections`, `instruments`) | key | Y103 | `name:` inside = load error; lists keep `name:` (`steps`, `sites`) |

### 2.4 Limits, bands, prompts

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `min` / `max` → `low` / `high` (+ `comparator`) | key | Y22, Y24 | band `when:` and instrument `range:` (limits already use `low`/`high` today) |
| `above` / `below` → removed | key | Y22 | |
| limit `characteristic_id` → `characteristic` | key | Y77 | today the model has both; one name remains |
| limit forms `lookup:` and `steps:` → removed (use bands) | key | Y81 | declared, never wired today |
| limit form `expr:` → deferred | key | Y81 | ROADMAP Later |
| limit form `callable:` stays | key | Y81 | |
| bands: ordered, first match → covered subsets, innermost wins | semantics | Y23 → Y34 | partial overlap = load error |
| prompt `prompt_type: input` → `text` | value | Y75 | |
| ← new `prompt_type: number`, `unit`, singular `limit:` | key | Y75 | |
| `auto_answer:` is a step key (prompt step), not part of the dialog shape | key | Y112 | see 2.3 |
| ← new profile switch `auto_confirm:`; ← new flag `--auto-confirm`; env `TESTERKIT_AUTO_CONFIRM` stays (exists today) | key | Y112 | order flag → env → profile; off = stand-ins ignored |
| `PromptConfig` keeps its class name | class | Y75 | |
| tolerance shape `{nominal, tolerance_pct \| tolerance_abs}` | shape | Y22 | code names kept |

### 2.5 Profile

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `facets: {test_phase: X}` → `test_phase: X` | key | Y17, Y35 | `test_phase` everywhere; never bare `phase` |
| `tests:` (by test function name) → `steps:` dict keyed by `step_path` in the profile's sequence | key | Y118 (amends Y88, Y89, Y94), Y95 | a bare name = a one-segment path from the top; `call/child` reaches inside a call; same string as data `step_path`; each entry replaces whole; no nested `steps:`; name-vs-path meanings and tie-break gone |
| profile `steps:` key matching nothing, or an unresolved path → load error | rule | Y94(1), Y118 | `profile show` lists what each key matched |
| ← new `sequence:` (singular, one profile = one sequence) | key | Y118 (replaces Y16/Y18 `sequences: [...]`) | selects that sequence (Y119); running the profile against another = error naming both |
| profile without `sequence:` = run settings only (`test_phase`, `stations`, `fixture`, `mock_instruments`, `auto_confirm`, `description`), works with any sequence; `params:` there = load error | rule | Y118 | amended for `steps:` by Y120, next row |
| profile without `sequence:`: `steps:` keyed by plain-pytest step paths (test name, `Class/method`) or pytest node ids | key | Y120 (amends Y118) | a name matching more than one collected test = load error naming the node ids; a key matching nothing = load error, except a test excluded by the run's selection is unmatched and `profiles show` lists it |
| Y120's "sequence-less profile may bundle pytest selection" → dropped | rule | Y130 (amends Y120, Y128) | a named repeatable selection is a sequence; an ad hoc one is `pytest -m` / `-k` / paths on the command line; a profile's step settings for discovered tests (previous row) stay |
| ← new `params:` | key | Y74, Y94, Y118 | sets the profile's sequence interface defaults (lowest tier); a call site or sweep still wins |
| ← new `mock_instruments:` | key | Y73 | |
| ← new `auto_confirm:` | key | Y112 | |
| ← new `skip: true` on a step override | key | Y18 | SKIPPED with reason |
| `station_type:` → `stations: [...]` | key | Y90 | same shape as fixture `stations:`; a check at run start, not a selector; omitted = any |
| `fixture:` stays | key | Y16, Y67 | |
| `verify_requires_limit` → removed; requirement `verify_limit_configured` in `phases.<phase>.require` in `testerkit.yaml` | key | Y91, Y124 | see 2.2 |
| profile `runner:` → removed (`addopts`, `plugins`, `parallelism`, `timeout`, `markers`); `markexpr` and `keyword` → removed; no profile `addopts:` either | key | Y92, Y128, Y129, Y130 | a profile containing `addopts:` = load error naming where the option goes: `pytest.ini` / `pyproject.toml` project-wide, the command line per run (`-p` plugins, `-n` parallelism, CI `--junitxml`, `-x`, `-m`); timeout → step `marks: [{timeout: N}]`. Profile addopts never took effect today (set too late in `pytest_load_initial_conftests`); `apply_profile_addopts_env` and its header line are removed (Y130) |
| profiles present, none selected → run with no profile + tip line (replaces today's error) | rule | Y132 | `testerkit: no profile (available: production, characterization — use --test-profile <name>)`; no profile files → no tip; `default_profile` still applies; `--no-test-profile` skips it (Y97); a profile is never required, an instruction never auto-picked (Y96) |
| `testerkit.yaml` inline `profiles:` → removed; top-level `runner:` → removed | key | Y127 | every profile is a file in `profiles/` (Y59); project-wide pytest options go in `pytest.ini` / `pyproject.toml` `[tool.pytest.ini_options]` `addopts`; loading either retired key = error naming the new home |
| `--strict-traceability` → removed; requirement `measurements_linked_to_spec` | flag | Y98, Y124 | see 2.2 |
| `--no-test-profile` stays; ← new `--no-sequence` | flag | Y97, Y125 | off switches for `default_profile` / `default_sequence`; `--no-sequence` with a profile bound to a sequence = error naming the profile (Y118, Y125) |

### 2.6 Station, instrument roles

| Old → New | Kind | Row | Note |
|---|---|---|---|
| station `station_type:` → `base:` | key | Y37, Y56, Y63 | variant designs only; `base:` links definitions only; a concrete bench copy (bench_01/02) has no replacement here, it becomes an asset record (Y63) |
| station `hostname:`, `location:` → asset record only | key | Y64, Y65 | |
| role `catalog_ref:` → `definition:` | key | Y60 | replaces Y39 `model:` and Y43 `instrument_id:` |
| role `resource:` → `resource_name:` | key | Y57 | passed to the driver unchanged |
| ← new role `serial_number:` (optional pin) | key | Y39, Y61, Y62 | `serial:` in Y39, `serial_number` from Y61 on |
| role `type`, `driver`, `mock`, `mock_config` stay | key | Y60, Y40, Y73 | `type` omittable when `definition` gives it |
| role `channels:` map → removed | key | Y105 | nothing reads it (`models/station.py:32`); channel = fixture connection `instrument_channel` |
| role `description:` kept (optional free text) | key | Y105 | same word everywhere; never in run data |
| station `supported_phases` → removed | key | Y104 | unenforced; compatibility = profile `stations:` + fixture `stations:` |
| `StationType`, `validate_station_against_type` → removed; template `InstrumentConfig` → removed (implied) | class | Y37 | the template class goes with `stations/types/`; Y37 does not name it |
| `StationType` `settings: dict` → removed | key | Y53 | dies with Y37 |
| the `instruments:` map keyed by role stays | key | Y60 | each key is a role |

### 2.7 Fixture

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `part_id` → `parts: [...]` | key | Y69 | a family is a definition id in the list |
| `part_family`, `part_revision` → removed | key | Y69 | revision is checked on the part (Y66) |
| `station_types` → `stations: [...]` | key | Y69 | |
| connection `instrument:` → `instrument_role:` | key | Y60 | |
| route `switch:` → `switch_role:` | key | Y60 | |
| `uut_resource` (and per site) → `uut_resource_name` | key | Y101 | stays on the fixture; fixture asset may override it (and per-site values) |
| omitted `parts:` / `stations:` = any; `[]` = load error | rule | Y100 | omitted `parts:`: every `uut_pin` must exist on the selected part; omitted `stations:`: every `instrument_role` on the station |
| connection `name:` (and every dict entry's `name:`) → removed | key | Y103 | the dict key is the name |
| ← new rule: one connection per (pin, function) per site | rule | Y121 (replaces AD12) | optional `function:` tells connections on one pin apart; same pin + same function (or both without), in one site = load error naming both; a characteristic with more than one candidate connection = error naming them (today: first function-less wins) |
| ← new: `connections:` and `sites:` together on one fixture | key | Y122 | today mutually exclusive; a site entry changes only the fields it names; a site-only connection must be complete |
| ← new `serialized: true` | key | Y45, Y67 | opt-in per fixture |
| ← new `driver:`, `resource_name:`, `instruments:` (active fixture) | key | Y60, Y65, Y70 | |
| ← new optional `manufacturer`, `model`, `revision` | key | Y66 | |
| ← new `base:` | key | Y56, Y63, Y69 | variants |

### 2.8 Asset records

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `InstrumentAssetFile` → `InstrumentAsset` / `FixtureAsset` / `StationAsset` | class | Y65 | discriminated by which definition key is present |
| ← new `instrument:` \| `fixture:` \| `station:` (exactly one) | key | Y59, Y65 | |
| `info.serial` → `serial_number` (required, free text) | key | Y43, Y65 | |
| `info.manufacturer`, `info.model`, `info.firmware` → removed | key | Y59, Y65 | belongs to the definition |
| `id`, `protocol`, `driver`, `resource` → removed | key | Y38, Y65 | belongs to the bench role |
| `catalog_ref` → the asset's `instrument:` key | key | Y59, Y65 | names the definition the asset is a copy of |
| `calibration.due_date` → `cal_due` | key | Y65 | same name as run `instruments[]` |
| `calibration.last_cal` → `cal_last` | key | Y65 | |
| `calibration.certificate` → `cal_certificate` | key | Y65 | |
| `calibration.lab` → `cal_lab` | key | Y65 | |
| ← new `location` | key | Y65 | |
| ← new station and fixture asset: `instruments.<role>.{resource_name, serial_number}`; station only: `hostname` | key | Y62, Y65 | |
| ← new active fixture asset: `resource_name` | key | Y65 | |
| ← new fixture asset: `uut_resource_name` (and per-site values) | key | Y101 (amends Y65) | per-copy override of the definition's default |
| asset `options` → not added | key | Y107 | Y65 stands; ROADMAP Later (with `*OPT?` reading) |

### 2.9 Instrument definition and part definition

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `InstrumentCatalogEntry` → `InstrumentDefinition` | class | Y65 | |
| `Part` → `PartDefinition` | class | Y65 (implied) | |
| `FixtureConfig` → `FixtureDefinition` | class | Y65 | |
| `StationConfig` → `StationDefinition` | class | Y65 | |
| `type: scope` / `fgen` / `eload` (shipped) → canonical `oscilloscope` / `function_generator` / `electronic_load` | value | Y60 follow-up | canonical = `InstrumentType` enum |
| `capabilities[].signals.*.range: {min, max}` → `{low, high}` | key | Y22, Y24 | |
| ← new optional `revision` | key | Y66 | `manufacturer` + `model` + `revision` |
| `scaffold: true` → removed; ← new optional `datasheet:` (path or URL) | key | Y106 | present = checked against it; absent = not checked; the key part definitions already have; never in run data |
| `driver:` optional on definition and role | key | Y40 | |

### 2.10 Run, step, vector, measurement, instrument entry (data)

| Old → New | Kind | Row | Note |
|---|---|---|---|
| run `part_id` → `part_definition` | column | Y64 | |
| run `station_id` → `station_definition` | column | Y64 | |
| run `station_type` → removed | column | Y64 | retires Y56's `station_family` column |
| run `fixture_id` → `fixture_definition` | column | Y64 | |
| ← new run `station_serial_number` | column | Y64 | |
| ← new run `fixture_serial_number` | column | Y45, Y64 | |
| ← new run `station_manufacturer`, `station_model`, `fixture_manufacturer`, `fixture_model` | column | Y66 | filled only when set on the definition |
| ← new run `sequence_id`, `profile_id` | column | Y36, Y80 | empty on bare runs |
| ← new run `uut_identity_source` (`reported\|entered\|config`) | column | Y108 | `reported` = unit's driver said it; `entered` = scanned/typed/flag; `config` = copied from the part file |
| latest/first key: partition `(uut_serial_number, part, station, phase)` → `(uut_part_number, uut_serial_number, test_phase, sequence_id)` | semantics | Y83 | adds sequence, drops station |
| run `station_hostname`, `station_name`, `station_location`, `machine_id`, `part_name`, `part_revision`, `uut_*`, `test_phase` stay | column | Y64, Y66, Y80 | |
| step `step_node_id` → `step_target` | column | Y76 | value of the step's `test:`/`sequence:`/`prompt:` |
| ← new step `step_type` (test\|sequence\|prompt) | column | Y75, Y76 | |
| step `step_module`, `step_file`, `step_class`, `step_function` → removed | column | Y76 | pieces of the node id |
| step `step_name`, `step_path`, `step_index`, `step_retry`, `step_markers`, start/end, outcome stay | column | Y76 | `step_name` = name as written |
| measurement `characteristic_id` → `characteristic` | column | Y77 | |
| measurement `instrument_name` → `instrument_role` | column | Y52, Y58, Y60 | |
| measurement `instrument_resource` → removed | column | Y58 | read from `instruments[role]` |
| measurement `instrument_channel`, `uut_pin`, `fixture_connection`, `spec_ref`, `limit_*` stay | column | Y58, Y80 | |
| `instruments[].name` → `role` | nested field | Y52, Y60 | |
| `instruments[].id` → `definition` | nested field | Y52, Y60 | today it duplicates the role |
| `instruments[].resource` → `resource_name` | nested field | Y57 | |
| ← new `instruments[].identity_source`, `cal_source` (`reported\|config\|none`) | nested field | Y43, Y108, Y109 | value `instrument` became `reported` |
| `instruments[]` `protocol`, `driver` stay | nested field | Y87 | |
| `instruments[]`: one entry per role, field-level cascade | semantics | Y42 | today duplicates (`[psu, dmm, psu, dmm]`) |
| event `InstrumentConnected.instrument_id` → `definition` | event field | Y52, Y60 (implied) | |
| event `InstrumentConnected.resource` → `resource_name` | event field | Y57 | |
| event `InstrumentConnected.serial` → `serial_number` | event field | Y52, Y113 | same renames on the event as on the bare instance fields |
| events `InstrumentSet` / `InstrumentConfigure` / `InstrumentReserved` / `InstrumentReleased` `.resource` → `resource_name` | event field | Y57, Y102, Y125 | bare `resource_name` on `InstrumentSet` / `InstrumentConfigure` (Y125) |
| events `InstrumentReserved` / `InstrumentReleased` `.instrument_id` → `role` | event field | Y125 (Y52, Y57, Y60, Y113) | an instrument event's own fields are bare and follow the run `instruments[]` entry |
| event `MeasurementRecorded` mirrors the measurement columns | event field | Y52, Y58, Y77 (implied) | `instrument_name`, `instrument_resource`, `characteristic_id` |
| event `ChannelStarted.resource` / `ChannelDescriptor.resource` → `instrument_resource_name` | event field | Y102 | null for non-instrument channels |
| event `ChannelStarted.method` → `source_method` | event field | Y102 | the word channel samples already use |
| local file record `FileArtifactMetadata.resource` → `instrument_resource_name` | field | Y134 (2) (Y57, Y102) | same shape and rule as channels; sits beside `instrument_role` |
| step `step_target` of a prompt step = its message text | column | Y87 | |
| every `*_source` value set: `reported\|config\|none` (unit adds `entered`) | semantics | Y108, Y109 | run data only; nobody types it |
| demotion-reason field → not added | none | Y50 | derivable from `git_commit` ending `-dirty` + `instruments[].mocked` |

### 2.11 CLI flags, env, commands

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `--part` → removed (errors naming `--uut-part-number`) | flag | Y31 | |
| ← new `--sequence <id>` | flag | Y14, Y17 | |
| ← new `--fixture-serial` | flag | Y45, Y87 | env `TESTERKIT_FIXTURE_SERIAL` |
| ← new `--station-serial` | flag | Y64 | |
| `--guardband` → removed | flag | Y82 | |
| facet flags → removed | flag | Y17, Y132 | `--test-profile`, `--test-phase`, `--no-test-profile` stay (Y97); profiles are picked only by `--test-profile` or `default_profile` (Y132) |
| ← new `--no-sequence` | flag | Y97, Y125 | off switch for `default_sequence`; with a sequence-bound profile = error naming the profile (Y125) |
| `--strict-traceability` → removed | flag | Y98, Y124 | requirement `measurements_linked_to_spec` |
| ← new `--auto-confirm` | flag | Y112 | env `TESTERKIT_AUTO_CONFIRM`; profile `auto_confirm:` |
| env var names follow flag names: `TESTERKIT_<FLAG>` (`--fixture-serial` → `TESTERKIT_FIXTURE_SERIAL`) | env | Y87 | |
| `--operator` help → "Operator id (badge or login)" | text | Y80 | `pytest_plugin/hooks.py:1100` |
| `--uut-serial`, `--uut-part-number`, `--uut-revision`, `--operator`, `--station`, `--fixture` stay | flag | Y36, Y31 | shortened forms allowed; the log spells the serial flag `--uut-serial-number` once (Y61), this page follows Y36/Y113 `--uut-serial` |
| command-line tier of the override order = the run-level flags only (`--sequence`, `--test-profile`, `--fixture`, `--station`/`--station-serial`, `--mock-instruments`, `--auto-confirm`, `--uut-*`); no flag overrides step fields | rule | Y117 | limits and params are never set by a flag |
| `testerkit station init` → `testerkit station setup` | command | Y68 | |
| `testerkit station update` → folded into `station setup` | command | Y68 | |
| `testerkit station validate` → `testerkit station check` (one command; `--strict` removed) | command | Y126 (Y68, Y41) | "validate" = config files are correct, no hardware (`testerkit validate`); "check" = the hardware is what the files say (`station check`, `fixture check`); any identity mismatch is already an error (Y41) |
| ← new `testerkit fixture setup <name>` | command | Y68, Y136 | |
| ← new `testerkit sequence list`, `sequence show <name>`, `profile list [--test-phase] [--sequence]`, `profile show <name>` | command | Y18, Y35, Y54, Y125, Y136 | `show` prints resolved values with origin and takes no `--sequence`: a bound profile names its sequence (Y118/Y119); for a sequence-less profile it shows the plain-run matches and unmatched keys (Y120, Y125) |
| ← new `testerkit station list` shows `ft_bench (base of bench_07, bench_08)`; `station show <name>` | command | Y56, Y136 | singular group, not `stations` |
| ← new `testerkit fixture list` / `show <name>` / `check <name>`; `part list` / `show <name>`; `instrument list` / `show <name>` (definitions); `asset list` / `show <serial>` | command | Y136 | one singular group per kind, verbs as subcommands; folders stay plural |
| `testerkit catalog datasheet` → `testerkit instrument datasheet`; `testerkit instrument list` / `show` / `cal` (asset files) → `testerkit asset list` / `show` / `cal` | command | Y87, Y136 | the old `instrument` group's meaning moves to `asset`; `instrument` now means definitions |
| `DiscoveryProtocol` → `InstrumentDiscovery`; ← new `FixtureDiscovery`; no `kind`, no `types` list | plugin | Y133 (replaces Y70's `kind`) | a subclass that sets `name` registers itself; setup filters by class; entry point group `testerkit.discovery` unchanged |
| `DiscoveryProtocol.get_info(resource)` → `InstrumentDiscovery.get_info(resource_name)` | plugin | Y102, Y133 | docstrings say "resource names" |
| observer `observer_protocols` → `driver_libraries`; `detect_protocol` → `detect_driver_library`; `get_observer_class(protocol)` → `get_observer_class(driver_library)`; "observer protocol name" → "driver library name" | plugin | Y135 | `DriverObserver`, "observer" and the `testerkit.observers` entry point stay |
| HTTP routes `/instruments/catalog/{entry_id}` → `/instruments/{id}`; `/instruments/assets…` → `/assets…` | route | Y134 (1) (Y59) | routes follow the folders; `/instruments/types` unchanged |
| test class's own group row in a plain pytest run: `step_type: sequence`, `step_target` = the class's node id | column value | Y134 (4) (Y13, Y76) | see 4.2 |
| `pytest --sequence X` with test paths / `-k` / `-m` → narrows X to the matching steps plus their `requires:`; others recorded not selected | rule | Y137 (Y21, Y8) | session line: `sequence buck, narrowed by tests/test_rail.py`; narrowing only removes steps |
| CLI commands and MCP kinds follow the folder renames (`catalog` → `instrument`, asset kinds → `asset`) | command | Y87, Y117, Y136 | the renamed command list is written in the execution plan |
| fixture "only one fitting" ask (Y67) → one selection rule per kind; every choice announced in one session line | semantics | Y96 (amends Y67) | flag → what the hardware says → `default_<kind>` → only one that exists → stop; see 3.11. Sequence: `--sequence` → profile `sequence:` → `default_sequence` → none (Y119) |

### 2.12 Concept words (full list in section 5)

| Old → New | Kind | Row | Note |
|---|---|---|---|
| catalog entry → instrument definition | concept | Y59, Y60 | |
| instrument asset file / unit record → asset | concept | Y59, Y60 | one physical unit |
| station type → station definition (`base:` family) | concept | Y37, Y56 | |
| `family` = a definition others build on with `base:` | concept | Y56 | prose only |
| gate / confirm → prompt step | concept | Y75 | |
| sidecar → sequence | concept | Y15 | |
| facet → removed | concept | Y17 | |
| `uut_resource` → `uut_resource_name`: "resource name" = the string, everywhere | concept | Y101, Y102 | |
| `auto_confirm` (switch) vs `auto_answer`/`auto_answers` (stand-in values) | concept | Y112 | CI only |

---

## 3. Before and after, per config kind

Running example: `examples/07-profiles/` (the fullest real project), plus
`examples/12-parallel-sites/` for sites.

### 3.1 `testerkit.yaml`

**Before** (`examples/07-profiles/testerkit.yaml`; keys per
`src/testerkit/models/project.py`)

```yaml
name: profiles-example
data_dir: data   # keep example data local — don't pollute global
default_station: bench_01
default_fixture: buck_3v3_bench
mock_instruments: true

# When several profiles are declared, bare ``pytest`` (no facet flags,
# no --test-profile) needs a tiebreaker. ``default_profile`` is what
# applies in that case. Pass --no-test-profile to skip profile resolution
# entirely, or pass facet flags / --test-profile to select one.
default_profile: development
```

**After**

```yaml
name: profiles-example
data_dir: data
default_station: bench_01          # kept (Y96)
default_fixture: buck_3v3_bench
default_sequence: rail             # Y21, Y85
default_profile: development
mock_instruments: true             # stays (Y73)
phases:                            # repo-wide, once (Y93); guardband_pct/tur_min dropped (Y82)
  production:
    require: [unit_serial_recorded, fixture_serial_recorded, instruments_in_calibration,
              measurements_linked_to_spec, verify_limit_configured]   # replaces the built-in list for this phase (Y124)
  # characterization omitted: its shipped default is [unit_serial_recorded] (Y124)
dimensions:                        # dict by name (Y99); exactly one of unit: / values:
  load_current: {unit: A}
  attenuator: {values: [mech, elec]}
units:                             # dict by name (Y99)
  LSB: {quantity: dimensionless}
```

- `default_sequence` added: runs with no test paths and no profile `sequence:` use it (Y21, Y29, Y85, Y119). `--no-sequence` turns it off for one run; `--no-test-profile` does the same for `default_profile` (Y97).
- `phases.<phase>.require:` is a list (set) of requirements, repo-wide, once (Y93, Y124). A phase is a label for how much a run's data can be trusted; it can carry requirements. The old keys `calibration`, `limits`, `traceability` and the values `warn`/`required`/`optional` are retired, with profile `verify_requires_limit` and `--strict-traceability` (Y124). An unknown entry = load error. A profile picks the phase; it cannot change the phase's list (Y124).
- The five requirements (Y124):
  - `unit_serial_recorded`: each unit's serial is known before step 1 (reported, flag, or asked); else the run does not start.
  - `fixture_serial_recorded`: a `serialized: true` fixture's serial is scanned or reported; else the run does not start.
  - `instruments_in_calibration`: every non-mocked declared instrument has a calibration record not past due, and an instrument-reported date must agree; all connected before step 1; else the run does not start, listing each. Not required = warning only.
  - `measurements_linked_to_spec`: with a part in use, every measurement names a `characteristic` or `uut_pin`; checked at the end of each step; else that test FAILED.
  - `verify_limit_configured`: a `verify()` with nothing configured = step ERRORED (a config mistake, not counted against yield).
- Shipped defaults when a phase has no written list: `development: [verify_limit_configured]`, `characterization: [unit_serial_recorded]`, `validation` / `production` / any other name: `[unit_serial_recorded, verify_limit_configured]`. Writing a list replaces the built-in one for that phase; the start banner names any built-in requirement a written list leaves out (Y124).
- Untrustworthy runs (mocks, uncommitted changes, no git) are relabelled `development`; requirements follow the stamped phase (Y50, Y124).
- Three limit states (Y124): configured → judged; explicit `null` → recorded DONE, never an error, in any phase; nothing set → the phase decides (`verify_limit_configured` required → ERRORED; else DONE plus one warning per name). `measure()` always records; prompts without `limit:` are DONE; a run where nothing was judged rolls up DONE.
- Messages (Y124): every requirement in force is listed in the start banner with the file line that turned it on; every stop or failure names the requirement, that line, what was found, and the fix.
- **Superseded in part by Y168:** condition names are free and matched exactly; the shipped condition-name list and its synonyms are dropped (units and measurement functions stay). Earlier text: `dimensions:` / `units:` shape (Y99): a dimension has one `unit:` (band maths in that unit) or `values: [...]`, plus optional `synonyms:`; a unit declares `quantity:` from a closed shipped list. No conversion factors, no SI prefixes on project units. A name colliding with a shipped one, or a unit like `mV`, = load error. `when:` keys match the standard name after synonyms (with a warning).
- `default_station` is the station fallback after `--station`/`--station-serial` and the hostname match; with exactly one station definition it is not needed (Y96).
- `default_sequence` is third in the sequence order: `--sequence` → the profile's `sequence:` → `default_sequence` → none (Y119).
- Inline `profiles:` and top-level `runner:` are removed from this file (Y127): every profile is a file in `profiles/`; project-wide pytest options live in `pytest.ini` / `pyproject.toml`. Loading either key = error naming the new home. Nothing pytest-related lives in `testerkit.yaml` (Y130).
- Profiles present but none selected (no `--test-profile`, no `default_profile`): the run uses flags and this file's defaults, with one tip line, not an error (Y132).
- `mock_instruments` stays here and a profile may also set it; order
  `--mock-instruments`/`--no-mock-instruments` → `TESTERKIT_MOCK_INSTRUMENTS` →
  profile → `testerkit.yaml` → off (Y73). The `pytest.ini` `addopts` route is not required.
- `required_inputs:` stays; its prompt entries use `prompt_type: text` instead of `input` (Y32, Y75). Entries are a dict keyed by name, no inner `name:` (Y103).
- Unit names in any config file must be known or declared; unknown = load error (Y72).

### 3.2 Part file

**Before** (`examples/07-profiles/parts/buck_3v3.yaml`, trimmed)

```yaml
id: buck_3v3
part_number: DEMO-BUCK-3V3
name: Demo 3.3 V Buck Converter
revision: A
description: 5 V to 3.3 V buck converter, 500 mA max.
pins:
  TP_VIN:  {name: TP1, net: VIN_5V}
  TP_VOUT: {name: TP2, net: VOUT_3V3}
  TP_GND:  {name: TP3, net: GND}
characteristics:
  input_voltage:
    function: dc_voltage
    direction: input
    unit: V
    pin: TP_VIN
    bands:
      - value: 5.0
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - value: 3.3
```

(`pins` shown in flow form; the real file writes each pin on three lines.)

**After** (file `parts/buck_3v3.yaml`)

```yaml
part_number: DEMO-BUCK-3V3         # natural key (Y66)
name: Demo 3.3 V Buck Converter    # label (Y80)
revision: A                        # present = this revision only (Y31)
description: 5 V to 3.3 V buck converter, 500 mA max.
pins:                              # dict by name; no `name:` inside an entry (Y103)
  TP_VIN:  {designator: TP1, net: VIN_5V}     # was `name: TP1` (Y114)
  TP_VOUT: {designator: TP2, net: VOUT_3V3}
  TP_GND:  {designator: TP3, net: GND, type: ground}   # `type:` was `role:` (Y114); default signal; `type: ground` added to illustrate (the before has no `role:`)
characteristics:
  input_voltage:
    function: dc_voltage
    direction: input
    unit: V
    pin: TP_VIN
    bands:
      - value: 5.0
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - value: 3.3
```

- `pins:` / `characteristics:` entries: the dict key is the name, written once; a `name:` inside an entry = load error naming the key (Y103).
- Pin fields: `name:` → `designator:` (the board's pin label, kept), `role:` → `type:` (`signal|ground|power|reference`) (Y114).
- `id:` removed; the file name `buck_3v3` is the id (Y64). Run column `part_id` → `part_definition` (Y64).
- `part_number` + `revision` are the natural key; two files claiming one pair = load error (Y31, Y66). A file without `part_number:` falls back to its file name, not `id` (Y87).
- Class `Part` → `PartDefinition` (Y65, implied).
- `base:` stays and now follows the one merge rule (Y56, Y78; check today's merge first).
- Part `description:` is the same word as on station, fixture, role, connection and step (Y105, Y110).
- The part is never patched by sequences or profiles (Y15, Y79). Part selection: `--uut-part-number` → unit-reported part number → the only part file; no default (Y96, Y31).
- No other key changes in this file; the characteristic body is untouched.

**Bands with conditions** — before (`SpecBand` docstring, `src/testerkit/models/capability.py:182`) and after:

```yaml
# before
bands:
  - when:
      frequency: {min: 3, max: 5, unit: Hz}
    accuracy: {pct_reading: 0.35, pct_range: 0.03}
```
```yaml
# after (Y22, Y24, Y34)
bands:
  - when:
      frequency: {low: 3, high: 5, unit: Hz}      # comparator default GELE
    accuracy: {pct_reading: 0.35, pct_range: 0.03}
```

- `min`/`max` → `low`/`high` + optional `comparator` (Y22, Y24); `min`/`max` give a did-you-mean error.
- Bands are an unordered set of boxes; overlapping rows must be nested, innermost wins; partial overlap or identical rows = load error (Y34).
- Every `when:` name needs a value source (Y22); a planned vector in a gap = load error, run-time gap = step ERRORED (Y23, Y34).
- `when:` value forms: a bound, a single value, or a list (any-of) (Y22).

### 3.3 Instrument definition (was catalog entry)

**Before** (`examples/07-profiles/catalog/generic_dmm.yaml`, trimmed; the shipped
`src/testerkit/catalog/generic/generic_dmm.yaml` also has `scaffold: true`)

```yaml
id: generic_dmm
manufacturer: Generic
model: DMM
name: Generic Digital Multimeter
description: General-purpose DMM for DC/AC voltage, current, and resistance measurement
type: dmm
channels:
  '1':
    terminals: [hi, lo]
    connector: binding_post
    ground: shared
capabilities:
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range:
        min: 0.001
        max: 1000
        unit: V
- function: ac_voltage
  direction: input
  signals:
    voltage:
      range:
        min: 0.001
        max: 750
        unit: V
  attributes:
    bandwidth:
      range:
        min: 3
        max: 300000
        unit: Hz
```

**After** (file `instruments/generic_dmm.yaml`)

```yaml
manufacturer: Generic              # natural key (Y66)
model: DMM
name: Generic Digital Multimeter
description: General-purpose DMM for DC/AC voltage, current, and resistance measurement
type: dmm                          # category only (Y60)
datasheet: docs/generic_dmm.pdf    # optional path or URL (Y106); absent = not checked
channels:
  '1':
    terminals: [hi, lo]
    connector: binding_post
    ground: shared
capabilities:
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range:
        low: 0.001
        high: 1000
        unit: V
- function: ac_voltage
  direction: input
  signals:
    voltage:
      range:
        low: 0.001
        high: 750
        unit: V
  attributes:
    bandwidth:
      range:
        low: 3
        high: 300000
        unit: Hz
```

A variant model builds on it:

```yaml
# instruments/generic_dmm_hv.yaml
base: generic_dmm                  # Y56, Y63
manufacturer: Generic
model: DMM-HV
name: Generic HV Digital Multimeter
```

- Folder `catalog/` → `instruments/` (Y59). Class `InstrumentCatalogEntry` → `InstrumentDefinition` (Y65).
- `id:` removed; file name is the id. A duplicate id = load error (Y64). To vary a generic definition, copy it into the project (`testerkit instrument new --from <generic>`) and give the copy a new id + `base:` (Y171).
- `range: {min, max}` → `{low, high}` (Y22, Y24).
- `revision:` optional (Y66). `driver:` optional default driver class (Y40). `base:` allowed on every definition kind (Y56).
- `type` is a category from `InstrumentType`; shipped `scope`, `fgen`, `eload` are rewritten to `oscilloscope`, `function_generator`, `electronic_load` (Y60 follow-up).
- `scaffold: true` removed (nothing in Python reads it); optional `datasheet:` replaces it: present = checked against that document (written by the datasheet pipeline), absent = not checked (setup-written identity-only definitions, shipped generics). No verdict effect, never in run data (Y106). `testerkit station setup` writes no flag (Y68, Y106). The datasheets skill's fast path is renamed so "scaffold" keeps one meaning (Y106).
- Instrument `channels:` on the definition (what channels exist) stays; the role-level `channels:` is what retired (Y105).
- An instrument definition has no address; `resource_name` belongs to the bench role (Y65). `serial_number`, `hostname`, `location`, `cal_*` live only in asset records (Y64). Station and fixture definitions may state `resource_name` as an overridable default (see 3.5, 3.6).

### 3.4 Asset records (instrument, fixture, station)

**Before** — today's instrument asset file. No example project ships one; this is
what `testerkit init --tier bench` writes (`src/testerkit/init.py`,
`_create_starter_files`), schema `InstrumentAssetFile`
(`src/testerkit/models/instrument_asset.py`). Folder `instruments/`, file `psu.yaml`.

```yaml
id: psu                            # must equal the station role name (join by role)
protocol: visa
driver: testerkit.instruments.visa.VisaInstrument
resource: TCPIP::192.168.1.100::INSTR
info:
  manufacturer: Generic
  model: PSU
  serial: SIM-PSU-001
calibration:
  due_date: '2027-01-01'
  last_cal: '2026-01-01'
  certificate: CAL-PSU-2026-001
  lab: In-house
```

Today there is no fixture asset and no station asset (a second bench is a second
station file, 3.5).

**After** — one `assets/` folder, three kinds, one schema chosen by which
definition key is present (Y59, Y65).

```yaml
# assets/generic_psu_SIM-PSU-001.yaml     (file name is free, Y65)
instrument: generic_psu            # a definition id in instruments/
serial_number: SIM-PSU-001         # required, free text
cal_due: 2027-01-01
cal_last: 2026-01-01
cal_certificate: CAL-PSU-2026-001
cal_lab: In-house
location: Bay 3                    # optional
```

```yaml
# assets/bench_07.yaml                    (a physical copy of station `bench`)
station: bench
serial_number: "07"
hostname: FT-PC-07
location: Line 2, bay 7
instruments:
  psu: {resource_name: "TCPIP::10.0.7.11::INSTR"}
  dmm: {resource_name: "USB0::0x2A8D::0x0101::MY53001234::INSTR"}
```

```yaml
# assets/buck_3v3_bench_FX-0007.yaml      (a passive fixture copy, Y45, Y67)
fixture: buck_3v3_bench
serial_number: FX-0007
location: Cabinet B
```

- Run lookup at connect: the driver reports identity; model is checked against the role's `definition` (and any `serial_number` pin); the asset is found in `assets/` by definition + serial; cal facts are recorded (Y61).
- `id`, `protocol`, `driver`, `resource` removed: those belong to the bench role (Y38, Y65). `catalog_ref` → the asset's `instrument:` key (Y59, Y65).
- `info.manufacturer`/`model`/`firmware` removed: they belong to the definition; stating them in an asset = load error (Y59).
- `info.serial` → `serial_number`; `calibration.{due_date,last_cal,certificate,lab}` → flat `cal_due`, `cal_last`, `cal_certificate`, `cal_lab` — the same names as run `instruments[]` (Y65).
- An asset states per-copy facts only and can change nothing else (Y59, Y64). `base:` is never used for a physical copy (Y63).
- Cross-file checks at load: definition exists; definition + serial unique; `instruments:` keys are roles of that definition; `resource_name` only on a fixture whose definition has `driver:` (Y65).
- Station asset: `hostname` is allowed on stations only; the run picks the station by `--station`/`--station-serial` → `hostname` match → `default_station` → the only station definition → error (Y96, amends Y64; see 3.11). Two files naming one hostname = load error (Y62).
- Asset records are optional (Y38); `init` writes none (Y85); `station setup` writes them (Y68).
- `serial_number` is free text: barcode, asset tag, PC name (Y64).
- Instrument asset `options` (listed in Y38) is not added: nothing would use it; ROADMAP Later with `*OPT?` reading (Y107, Y65 stands).
- `cal_due` may also be reported by the driver as an optional attribute: recorded with `cal_source: reported`; a disagreement with the asset record stops the run when `instruments_in_calibration` is required (Y124). No attribute = asset record (`config`) or none (`none`). No fallback query (Y84, Y109).
- Station and fixture definitions may state `resource_name` as an overridable default (Y64); the asset overrides it per copy (Y65).
- A fixture asset may override the definition's `uut_resource_name` (and per-site values) for one copy (Y101):

```yaml
# assets/dual_site_bench_FX-0003.yaml
fixture: dual_site_bench
serial_number: FX-0003
uut_resource_name: COM5            # overrides the definition's default (Y101, amends Y65)
```

### 3.5 Station files

**Before** — single bench: `examples/07-profiles/stations/bench_01.yaml`, plus its
type `examples/07-profiles/stations/types/bench.yaml`.

```yaml
# stations/bench_01.yaml
id: bench_01
name: Bench 01
station_type: bench
description: Minimal bench — PSU sources the rail input, DMM measures the rail.
instruments:
  psu:
    type: psu
    driver: drivers.PSU
    resource: TCPIP::192.168.1.101::INSTR
    catalog_ref: generic_psu
    mock_config:
      set_voltage: 5.0
      set_current: 0.5
      measure_voltage: {nominal: 5.0, sigma: 0.02}
      measure_current: {nominal: 0.05, sigma: 0.004}
  dmm:
    type: dmm
    driver: drivers.DMM
    resource: TCPIP::192.168.1.102::INSTR
    catalog_ref: generic_dmm
    mock_config:
      measure_dc_voltage: {nominal: 3.30, sigma: 0.015}
      measure_dc_current: {nominal: 0.042, sigma: 0.003}
```
```yaml
# stations/types/bench.yaml
id: bench
description: |
  Minimal bench station-type — a PSU to source the UUT input and a DMM
  to measure the UUT output. ...
instruments:
  psu: {type: psu, driver: drivers.PSU}
  dmm: {type: dmm, driver: drivers.DMM}
```

**After** — single bench: one file, no type file, no asset (Y37, Y64).

```yaml
# stations/bench_01.yaml
name: Bench 01
description: Minimal bench — PSU sources the rail input, DMM measures the rail.
instruments:
  psu:
    type: psu
    definition: generic_psu
    driver: drivers.PSU
    resource_name: TCPIP::192.168.1.101::INSTR
    mock_config:
      set_voltage: 5.0
      set_current: 0.5
      measure_voltage: {nominal: 5.0, sigma: 0.02}
      measure_current: {nominal: 0.05, sigma: 0.004}
  dmm:
    type: dmm
    definition: generic_dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
    mock_config:
      measure_dc_voltage: {nominal: 3.30, sigma: 0.015}
      measure_dc_current: {nominal: 0.042, sigma: 0.003}
```

**Second bench of the same design.**

Before (constructed from `StationConfig`, `src/testerkit/models/station.py`; no
real file): a second concrete file naming the same type.

```yaml
# stations/bench_02.yaml
id: bench_02
name: Bench 02
station_type: bench
hostname: FT-PC-02
location: Line 2, bay 2
instruments:
  psu: {type: psu, driver: drivers.PSU, resource: "TCPIP::10.0.2.11::INSTR", catalog_ref: generic_psu}
  dmm: {type: dmm, driver: drivers.DMM, resource: "ASRL7::INSTR", catalog_ref: generic_dmm}
```

After: the design stays one definition file; each physical bench is an asset
record (Y62, Y63, Y64). Per-bench `hostname` and `resource_name`s live in the asset.
(This is a different project layout from the single-bench example above: here the
design is `bench`, so a fixture or profile `stations:` would list `bench`; sections
4.1 and 3.11 example 3 use this layout.)

```yaml
# stations/bench.yaml                     (the design; resource_name = default)
name: Bench
instruments:
  psu: {type: psu, definition: generic_psu, driver: drivers.PSU, resource_name: "TCPIP::192.168.1.101::INSTR"}
  dmm: {type: dmm, definition: generic_dmm, driver: drivers.DMM, resource_name: "TCPIP::192.168.1.102::INSTR"}
```
```yaml
# assets/bench_02.yaml
station: bench
serial_number: "02"
hostname: FT-PC-02
location: Line 2, bay 2
instruments:
  psu: {resource_name: "TCPIP::10.0.2.11::INSTR"}
  dmm: {resource_name: "ASRL7::INSTR", serial_number: MY53004321}   # pin: a COM port cannot say who is on it (Y39, Y65)
```

**Variant design with `base:`** (adds an HV supply).

Before (constructed): a second type file repeating every role, and a concrete
station naming it. After:

```yaml
# stations/bench_hv.yaml
base: bench                        # Y63: links definitions only
name: Bench with HV supply
instruments:
  hv_psu: {type: psu, definition: generic_psu, driver: drivers.PSU, resource_name: "TCPIP::192.168.1.110::INSTR"}   # new name adds
  dmm: {type: dmm, definition: generic_dmm_hv, driver: drivers.DMM}   # same name replaces the inherited entry WHOLE (Y78)
```

- `id:` removed (file name is the id, Y64). `station_type:` removed; a design is a station file and a variant uses `base:` (Y37, Y56, Y63). `stations/types/`, `StationType`, `validate_station_against_type` go (Y37).
- Role keys: `catalog_ref` → `definition`; `resource` → `resource_name` (Y57, Y60). `type`, `driver`, `mock`, `mock_config` unchanged (Y60, Y73). `type` may be omitted when `definition` gives it (Y60).
- `hostname` and `location` move off the definition into the asset record (Y64).
- `base:` merge (Y78): keyed maps merge by key; the same name replaces the entry whole (no field-level merge); a new name adds; `name: null` removes (a name the base lacks = load error); plain values and lists replace whole; chains allowed; a cycle = load error.
- A station family shows in tools: `testerkit station list` → `ft_bench (base of bench_07, bench_08)` (Y56, Y136). No `abstract` marker (Y56).
- Station says where, the instrument says who (Y38): roles are aliases role → `resource_name`; the identity that answers finds the asset.
- Identity mismatch stops the run in every phase (Y41); nothing declared is recorded `unchecked`.
- Two identical models with neither `resource_name` nor `serial_number` pinned = session-start error (Y38).
- Role binding: a test's role-named argument binds to the same-named station role (Y46).
- Per-bench facts are written by `testerkit station setup` (Y62, Y68); no machine-wide station file; only `machine_id` stays machine-wide (Y62).
- `supported_phases` (today a `StationConfig` field, `models/station.py:70`) is removed: unenforced, only displayed. Phase-to-station fit is stated on what is selected: profile `stations:` (Y90) and fixture `stations:` (Y69) (Y104).
- Role `channels:` map removed (nothing reads it); role `description:` kept as optional display text (Y105).
- Role entries are a dict keyed by role: no `name:` inside (Y103). Station selection: `--station`/`--station-serial` → hostname match (asset record) → `default_station` → the only station definition → error (Y96).

### 3.6 Fixture files

**Passive, wiring-only.**

Before (`examples/07-profiles/fixtures/buck_3v3_bench.yaml`)

```yaml
id: buck_3v3_bench
name: Buck 3.3 V Bench Fixture
description: Direct-wire bench fixture — PSU on VIN, DMM on VOUT.
part_id: buck_3v3
station_types: [bench]
connections:
  vin_source:
    name: vin_source
    uut_pin: TP_VIN
    net: VIN_5V
    instrument: psu
    instrument_channel: CH1
    instrument_terminal: hi
  vout_measure:
    name: vout_measure
    uut_pin: TP_VOUT
    net: VOUT_3V3
    instrument: dmm
    instrument_channel: '1'
    instrument_terminal: hi
```

After

```yaml
# fixtures/buck_3v3_bench.yaml
name: Buck 3.3 V Bench Fixture
description: Direct-wire bench fixture — PSU on VIN, DMM on VOUT.
parts: [buck_3v3]                  # Y69 (every uut_pin must exist on every listed part)
stations: [bench_01]               # Y69 (a station definition id; one that `base:`s on a listed one also counts)
connections:
  vin_source:                      # the key is the name; inner `name:` removed (Y103)
    uut_pin: TP_VIN
    net: VIN_5V
    instrument_role: psu           # was `instrument:` (Y60)
    instrument_channel: CH1
    instrument_terminal: hi
  vout_measure:
    uut_pin: TP_VOUT
    net: VOUT_3V3
    instrument_role: dmm
    instrument_channel: '1'
    instrument_terminal: hi
```

**Passive, serialized** (copies carry a label).

Before: not expressible (`FixtureConfig` is `extra=forbid`, no serial concept).
After:

```yaml
# fixtures/buck_3v3_bench.yaml  (+ one key)
serialized: true                   # Y45
```
```yaml
# assets/buck_3v3_bench_FX-0007.yaml
fixture: buck_3v3_bench
serial_number: FX-0007
```

**Fixture variant with `base:`.**

Before: copy the whole file under a new id. After:

```yaml
# fixtures/buck_3v3_bench_hv.yaml
base: buck_3v3_bench               # Y56, Y63, Y69
connections:
  vin_source:                      # same name: replaces the inherited entry whole (Y78)
    uut_pin: TP_VIN
    net: VIN_5V
    instrument_role: hv_psu
    instrument_channel: CH1
    instrument_terminal: hi
  vout_measure: null               # removes the inherited entry (Y78)
  vout_hv:                         # new name adds
    uut_pin: TP_VOUT
    net: VOUT_3V3
    instrument_role: dmm
    instrument_channel: '1'
    instrument_terminal: hi
```

`parts:`, `stations:` are plain lists, so a variant that sets them replaces the
list whole (Y78).

**Multi-site** (`examples/12-parallel-sites/fixtures/dual_site_bench.yaml`, left site shown).

```yaml
# before: every site repeats every connection (mutually exclusive with top-level connections)
id: dual_site_bench
part_id: dual_rail_uut
station_types: [bench]
sites:
  - name: left
    connections:
      vout: {name: vout, instrument: dmm, instrument_channel: "1", instrument_terminal: hi, uut_pin: TP_VOUT, net: VOUT_3V3}
      vin:  {name: vin, instrument: psu, instrument_channel: "1", instrument_terminal: hi, uut_pin: TP_VIN, net: VIN_5V}
  - name: right
    connections:
      vout: {name: vout, instrument: dmm, instrument_channel: "2", instrument_terminal: hi, uut_pin: TP_VOUT, net: VOUT_3V3}
      vin:  {name: vin, instrument: psu, instrument_channel: "2", instrument_terminal: hi, uut_pin: TP_VIN, net: VIN_5V}
```
```yaml
# after: shared connections once, each site states only what differs (Y122)
parts: [dual_rail_uut]
stations: [bench_dual]
uut_resource_name: COM3            # default (Y101); today `uut_resource`
connections:                       # shared; the left site's channels
  vout: {instrument_role: dmm, instrument_channel: "1", instrument_terminal: hi, uut_pin: TP_VOUT, net: VOUT_3V3}
  vin:  {instrument_role: psu, instrument_channel: "1", instrument_terminal: hi, uut_pin: TP_VIN, net: VIN_5V}
sites:                             # a list: position = site index (Y89, Y122)
  - name: left                     # lists keep `name:` (Y103)
    uut_resource_name: COM3        # per site (Y101)
  - name: right
    uut_resource_name: COM4        # illustrative value
    connections:                   # changes only the fields it names (Y122)
      vout: {instrument_channel: "2"}
      vin:  {instrument_channel: "2"}
```

(Before: `uut_resource` is a documented per-site key, `docs/how-to/execution/multi-uut-testing.md:16`; the example file does not set it, so the `uut_resource_name` lines (and the `COM3`/`COM4` values) are added to show the rename. The real file writes each connection on separate lines; `sites:` is a list
and keeps `name:` (Y89, Y103). `stations: [bench_dual]` is the example's station definition id; the
example today wrote `station_types: [bench]` with a station file naming `station_type: bench`.)

A site's connection entry is a named exception to whole-replace (Y78/Y79), like the asset overlay (Y59/Y64). A site key not in the shared `connections:` adds a site-only connection and must be complete (`uut_pin`/`net` + `instrument_role`), else load error naming it (Y122).

**Two connections on one pin** (Y121, replaces AD12): an optional `function:` tells them apart.

```yaml
connections:
  vout_dc: {uut_pin: TP_VOUT, net: VOUT_3V3, instrument_role: dmm,   instrument_channel: "1", instrument_terminal: hi, function: dc_voltage}
  vout_ac: {uut_pin: TP_VOUT, net: VOUT_3V3, instrument_role: scope, instrument_channel: "1", instrument_terminal: hi, function: ac_voltage}   # illustrative role
```

Same pin + same function (or both without one) in one site = load error naming both. A characteristic that needs a pin with more than one candidate connection = error naming the candidates (today the first function-less connection silently wins). A pin with one connection needs no `function:`; entry order is irrelevant. The check runs per site after merging (Y121, Y122).

**Active fixture with built-in instruments (Testblox-style).**

Before (constructed from `StationConfig` + `FixtureConfig`; today a fixture cannot
own a driver or instruments, so the cards sit on the station). Driver paths and
card names are placeholders.

```yaml
# stations/ctrl_bench.yaml
id: ctrl_bench
name: Controller bench
instruments:
  dmm: {type: dmm, driver: drivers.testblox.DmmCard, resource: "COM3::slot1", catalog_ref: pickering_dmm_card}
  mux: {type: switch, driver: drivers.testblox.MuxCard, resource: "COM3::slot2", catalog_ref: pickering_mux_card}
# fixtures/ctrl_ft.yaml
id: ctrl_ft
part_id: ctrl_board
station_types: [ctrl_bench]
connections:
  vout:
    name: vout
    uut_pin: VOUT
    instrument: dmm
    instrument_channel: "1"
    route: {switch: mux, channels: ["ch3"]}
```

After:

```yaml
# fixtures/ctrl_ft.yaml
manufacturer: Testblox             # optional equipment identity (Y66)
model: TB-BACKPLANE
driver: drivers.testblox.Backplane # the fixture can answer for itself (Y61, Y65)
resource_name: COM3                # overridable default (Y64)
parts: [ctrl_board]
instruments:                       # built-in instruments: same map, same entry (Y60, Y70)
  dmm: {type: dmm,    definition: pickering_dmm_card, driver: drivers.testblox.DmmCard, resource_name: "COM3::slot1"}
  mux: {type: switch, definition: pickering_mux_card, driver: drivers.testblox.MuxCard, resource_name: "COM3::slot2"}
connections:
  vout:
    uut_pin: VOUT
    instrument_role: dmm
    instrument_channel: "1"
    route: {switch_role: mux, channels: ["ch3"]}
```
```yaml
# assets/ctrl_ft_TB-0042.yaml
fixture: ctrl_ft
serial_number: TB-0042
# assets/pickering_dmm_card_P-11871.yaml
instrument: pickering_dmm_card
serial_number: P-11871
cal_due: 2027-06-01
```

- `id` removed (Y64). `part_id` → `parts: [..]`; `part_family`, `part_revision` removed; `station_types` → `stations` (Y69). `stations:` is left out above on purpose: omitted = any station, and every `instrument_role` must exist on the selected station (load check); `[]` = load error (Y100). Same for omitted `parts:` (every `uut_pin` must exist on the selected part).
- Connection and every other dict entry: the key is the name, no inner `name:` (Y103); `sites:` is a list and keeps `name:`.
- Connection `instrument:` → `instrument_role:`; route `switch:` → `switch_role:` (Y60).
- `serialized: true` is opt-in per fixture; the scan never chooses the definition (Y45, Y67).
- Instruments a fixture needs are derived from its `connections:` roles plus its own `instruments:`; checked at load against the station; no list (Y69).
- One role namespace across station and fixture `instruments:`; a duplicate = load error. An instrument that stays on the bench across fixture swaps goes in the station; one that leaves with the fixture goes in the fixture (Y70).
- An active fixture reports model + serial; checked like an instrument, no prompt (Y61, Y66, Y67). A wiring-only fixture or a development run asks nothing (Y67).
- `manufacturer` + `model` (+ `revision`) are optional on fixture/station definitions; when set, new run columns `fixture_manufacturer`, `fixture_model` fill (Y66).
- Fixture selection, no profile needed: `--fixture` → profile `fixture:` → `default_fixture` → none if no step needs one → the only fitting definition; several = ask (operator UI) or error listing them (development); none = error (Y96, amends Y67). A scan never selects a definition (Y67).
- `uut_resource` → `uut_resource_name`, on the fixture and per site; stays on the fixture; a fixture asset may override it (Y101). The multi-site example above shows it.
- `testerkit fixture setup <name>` writes the active-fixture file; passive wiring is typed by hand or by an AI agent (Y68, Y136). A fixture that identifies itself is found by a `FixtureDiscovery` plugin (Y133; Y70's `kind` attribute is retired).

### 3.7 Sidecar → sequence

Sidecars retire; their fields move to sequence steps (Y15). A test without a
sequence that needs YAML limits becomes a one-step sequence. No migration tool
(Y71): old keys fail at load with a did-you-mean.

**Before** (`examples/07-profiles/tests/test_rail.yaml`; the sweeps and per-phase
limits sat in the profiles, 3.9)

```yaml
# Sidecar is bench-fact only: which characteristic each test binds to.
tests:
  test_rail_within_spec:
    characteristics: [rail_3v3]

  test_rail_holds_across_input:
    characteristics: [rail_3v3]

  TestIdle:
    characteristics: [rail_3v3, idle_current]
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
      i_idle: {characteristic: idle_current, tolerance_pct: 20}
```

Another real sidecar, `examples/04-sidecar-markers/tests/test_rail.yaml`:

```yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
tests:
  TestIdle:
    limits:
      i_idle: {low: 0.0, high: 0.1, unit: A}
  test_rail_holds_across_input:
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
  test_intermittent_glitch:
    retry: {max_retries: 2, delay: 0.05}
```

**After** (`sequences/rail.yaml`, replaces the 07 sidecar and the `rail_family` profile's sweep)

```yaml
description: 3.3 V rail checks              # optional free text (Y110)
limits:                                     # sequence-wide default for its test steps (Y111)
  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
steps:
  - name: within_spec
    description: Rail inside tolerance at nominal input   # shown beside the name; not in run data (Y110)
    test: tests/test_rail.py::test_rail_within_spec
    characteristics: [rail_3v3]
  - name: holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    characteristics: [rail_3v3]
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
  - name: idle_current
    test: tests/test_rail.py::TestIdle::test_idle_current
    characteristics: [rail_3v3, idle_current]
    limits:                                 # merges by key: adds i_idle, inherits v_rail (Y78, Y111)
      i_idle: {characteristic: idle_current, tolerance_pct: 20}
  - name: no_load_voltage
    test: tests/test_rail.py::TestIdle::test_no_load_voltage
    characteristics: [rail_3v3, idle_current]
```

And the 04 sidecar's replacement (file-wide `limits:` and per-step `retry:`
now have a home, Y111):

```yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: within_spec
    test: tests/test_rail.py::test_rail_within_spec
  - name: holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
  - name: intermittent_glitch
    test: tests/test_rail.py::test_intermittent_glitch
    retry: {max_retries: 2, delay: 0.05}
  - name: idle_current
    test: tests/test_rail.py::TestIdle::test_idle_current
    limits:
      i_idle: {low: 0.0, high: 0.1, unit: A}     # the sidecar's TestIdle limit
  - name: no_load_voltage
    test: tests/test_rail.py::TestIdle::test_no_load_voltage
```

- File `sequences/<id>.yaml`; run with `pytest --sequence rail`, or bare `pytest` with `default_sequence: rail` (Y14, Y21).
- A step is one of `test:` / `sequence:` / `prompt:`; `test:` is a pytest node id (Y12, Y75). Step `name:` is unique in the sequence (Y76, amends Y51's `id`).
- A step carries today's marker fields unchanged — `limits`, `sweeps`, `mocks`, `retry`, `prompts`, `characteristics`, `connections` — plus `params`, `requires`, `on_fail`, `roles`, `description`, `auto_answers`, `marks` (plugin marks only; Y13, Y46, Y49, Y110, Y112, Y129, Y131).
- Sequence top level accepts the same marker fields as defaults for its test steps: `limits`, `retry`, `prompts`, `mocks`, `marks` (plus `params`, `sweeps`). Keyed maps merge by key: a step's `v_rail` replaces the sequence's `v_rail` whole, other names inherited. A call step does not carry these fields (Y161 replaces Y111's "calling step" tier). The caller's own defaults do not flow into the callee (Y111).
- Step names are identifiers: unique per level, no `/`; readable text goes in `description:` (Y88, Y89, Y110). Sequence `steps:` is a list (order = run order). Duplicate keys anywhere in YAML = load error naming file, line, key (Y88).
- `requires:` and `{output:}` are local names, resolved at the step's own level then outward; never into another group's children (Y88).
- `sequence_id` = the config file's file name (Y80).
- The test file is untouched; markers in code stay as defaults. Cascade, later wins: code default < sequence default < calling step < step < profile < command line (Y15, Y21, Y79). The command-line tier is the run-level flags only; no flag overrides step fields such as limits or params (Y117).
- A class is a code-defined sequence; a YAML step calling a whole class is deferred, so methods are listed as steps (Y13, Y86). Bare pytest shows the class as a group row (Y76).
- Same test twice in a sequence = two steps with their own config (S2, Y14).
- Limits: `characteristic_id` → `characteristic` (Y77); `{min, max}` → `{low, high}` (Y22).
- Part files are never patched by sequences or profiles (Y15, Y79).
- With no `default_sequence` (this project's `testerkit.yaml` sets `default_sequence: rail`, so bare `pytest` runs `rail`), bare pytest prints one friendly line: `Running without a sequence. Available: rail — use pytest --sequence <name>` (Y21, Y30).
- Bare runs count toward Latest with empty `sequence_id`; the Latest key is `(uut_part_number, uut_serial_number, test_phase, sequence_id)` (Y29, Y83).

### 3.8 Sequence patterns

Before for all of these: no equivalent (the deleted `TestSequenceConfig` is not
in the tree). The closest today is a sidecar entry (3.7) or a profile `tests:` entry (3.9).

**Params, sweeps, generators, `{param:}`.**

Before (`docs/how-to/execution/vector-expansion.md`, YAML sweep generators today):

```yaml
sweeps:
  - {vin: {linspace: [3.3, 5.5, 11]}}
  - {freq: {logspace: [1, 6, 6]}}
```

(The `arange` form appears in that page's Python example only; the After below also maps it.)

After:

```yaml
# sequences/line_reg.yaml
params: {vmin: 3.0, vmax: 6.0}     # the interface: names + defaults (Y54)
steps:
  - name: line_reg
    test: tests/test_rail.py::test_rail_holds_across_input
    characteristics: [rail_3v3]
    sweeps:
      - vin: {linear: {start: {param: vmin}, stop: {param: vmax}, step: 0.5}}   # Y11, Y55
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
    on_fail: stop                  # Y20
```

- Generators: `linear(start, stop, step= | count=)`, `logarithmic(start, stop, count=)`, `repeat(value, count)`; arguments always named; the same names in YAML now, in Python when the deferred test-code pass lands (Y11, Y117, Y49). `{linspace: [a, b, n]}` → `{linear: {start: a, stop: b, count: n}}`; `{arange: [a, b, s]}` → `{linear: {start: a, stop: b, step: s}}`; `{logspace: [a, b, n]}` → `{logarithmic: {start: a, stop: b, count: n}}` (Y11; both ends now included; a step that does not land on `stop` is a load error).
- Same layer keys step together (equal lengths); separate layers multiply, outer to inner (Y6). `sweeps` = the loop definition; vectors = the expanded rows (Y3).
- `{param: name}` is allowed in `params:`, `sweeps:` values, list elements, a whole list, and generator arguments; resolved before generators expand; type-checked; never inside limits (Y21, Y55).
- A test argument gets a value only from its own step: a constant or `{param:}`. No by-name flow between steps (Y21).
- A sequence's top-level `params:` is its interface; callers and profiles may set only declared names (Y54, Y74). `testerkit sequence list` shows `line_reg(vmin=3.0, vmax=6.0)` (Y54, Y136).
- A vector-count preview is shown before running (config-design §3.5 example: `vin(3) × load(2) = 6 vectors, outer: vin`); the equal-length check runs after references and generators resolve (Y21, Y55).
- `on_fail: continue` is the default; `stop` = pytest `-x` semantics (Y20).
- Who walks the vectors follows the test signature (Y47, existing behaviour).

**Sub-sequence call.** (`sequences/buck.yaml` below also holds the prompt steps `lid`, `lid_state`, `chamber_actual` and the test step `rail` of "Prompt steps" later in this section; they are shown separately.)

```yaml
# sequences/temp_points.yaml
params: {temp: 25}
steps:
  - name: rail
    test: tests/test_rail_temp.py::test_rail_at_temp   # illustrative test taking `temp`
    params: {temp: {param: temp}}
    limits: {v_rail: {characteristic: rail_3v3, tolerance_pct: 2}}
```
```yaml
# sequences/buck.yaml
steps:
  - name: temp_points
    sequence: temp_points          # Y75: a step calls another sequence
    sweeps:
      - temp: [-10, 25, 70]        # a call may sweep only the callee's declared params (Y21)
    on_fail: continue              # the calling step decides whether `stop` inside ends the run (Y20)
```

- Data shows a group row for the call with the inner steps under it (section 4). Only a profile may reach inside a called sequence, by path key `temp_points/rail`; callers never do, and call-site differences go through the call's `params:` (Y88, Y89, Y95). A call step carries only `params`, `sweeps` and its own fields, not the callee's marker fields (Y161, replaces Y111).
- Cascade for a sub-sequence param: sequence default → profile → calling sequence's arguments (Y74).
- Every measurement in a call or loop records the params and loop values as `inputs` (Y53).
- `requires:` may name a sub-sequence call; it must pass whole (Y19).

**Prompt steps.**

Before (constructed from `PromptConfig`, `src/testerkit/models/test_config.py:550`):
the test-asked map on a sidecar entry; `gate:` (Y20) and sequence-level prompts
were never built.

```yaml
tests:
  test_polarity:
    prompts:
      polarity: {message: "Which polarity?", prompt_type: choice, choices: [pos, neg]}
      note: {message: "Operator note", prompt_type: input}
```

After:

```yaml
steps:
  - name: lid
    prompt: "Close the lid, then continue"            # one-line string = confirm (Y75)
  - name: lid_state
    prompt:
      message: "Is the lid closed?"
      prompt_type: choice
      choices: ["closed", "open"]                      # quote: YAML 1.1 reads bare yes/no as booleans
      limit: {comparator: EQ, nominal: "closed"}       # text nominal, EQ/NE only (Y75)
  - name: chamber_actual
    description: Operator reads the chamber display      # Y110
    prompt:
      message: "Chamber reading"
      prompt_type: number
      unit: degC
      limit: {low: 24, high: 26}                       # unit defaults to the prompt's
    auto_answer: 25                                    # CI stand-in, a step key, not part of the dialog (Y112)
  - name: rail
    test: tests/test_rail_temp.py::test_rail_at_temp
    requires: [lid]
    params: {temp: {output: chamber_actual}}           # implies requires: [chamber_actual] (Y75)
    prompts:                                           # the test asks via prompt("polarity")
      polarity: {message: "Which polarity?", prompt_type: choice, choices: ["pos", "neg"]}
      note: {message: "Operator note", prompt_type: text}
    auto_answers: {polarity: pos, note: "ci run"}      # plural dict by prompt name (Y112)
```

- Step type is exactly one of `test:` | `sequence:` | `prompt:`; run column `step_type` (Y75).
- One dialog shape (`PromptConfig`): `message`, `prompt_type` = `confirm` | `choice` | `text` | `number` (`input` → `text`), `choices`, `unit`, `timeout_seconds`, `limit` (Y75).
- Plural = map keyed by name (`limits`, `prompts`, `params`, `sweeps`); singular = one value (`prompt`, `test`, `sequence`, `limit`) (Y75).
- `gate:` and `expect:` are retired; plural `limits:` on a prompt step is retired; "declined → TERMINATED" is retired: a wrong answer is FAILED, operator Stop/cancel/timeout is TERMINATED with cleanup (Y75).
- No limit → DONE; meets → PASSED; misses → FAILED with the default `on_fail: continue`; protection is `requires:` (Y75).
- A prompt step accepts only `name`, `prompt`, `params`, `sweeps`, `requires`, `on_fail`, `description`, `auto_answer`; anything else = load error (Y113 = Y75(9) + `description` Y110 + `auto_answer` Y112).
- Recorded: every answer as a typed output; a judged number also as a measurement named by the step name (or the `prompts:` key). Text answers are not measurements (Y75).
- A `limit:` in a `prompts:` entry plus the same name in the test's `limits:` = load error (Y75).
- A prompt step with its own `sweeps:` cannot be an `{output:}` source; use a looped sub-sequence (Y75).
- Message placeholders are bare `{name}` from the step's own params only; unknown = load error (Y75).
- CI (Y112, completes Y75): `auto_confirm:` (profile) / `--auto-confirm` / `TESTERKIT_AUTO_CONFIRM`, order flag → env → profile; off = stand-ins ignored, operator asked. On: confirms get Continue; other prompts need a stand-in or error naming the step; stand-ins are judged; any run with an automatic answer is stamped `development`.
- Stand-ins are step keys: prompt step `auto_answer: <value>`; test step `auto_answers: {<prompt name>: <value>}`; both usable as sequence-wide defaults (Y111). A value may be `{param: name}` from the step's own params (one line answers every vector of a swept prompt); a plain value applies to every vector and site. A profile overrides by step name/path as a plain value (see 3.9).
- Load checks: an `auto_answers:` key naming no prompt in that step's scope = error; a choice answer must be one of `choices`. Code form: `@pytest.mark.testerkit_auto_answers(...)`. Today the auto paths give first choice / empty string (`prompts/core.py` `_auto_confirm`, `api/dialogs/manager.py`); both change. Falling back to a limit's exact `EQ` nominal is deferred (ROADMAP).
- `step_target` of a prompt step = its message text (Y87).

**Step role re-point.**

```yaml
- name: rail_b
  test: tests/test_rail.py::test_rail_within_spec
  roles: {dmm: dmm2}               # the test's `dmm` is the sequence's `dmm2` (Y46, amended by Y156)
```

Checked at load (Y156, Y163): the target is a role of the sequence (by name
when the sequence declares none), something in the step requests the role
name, and no session-scoped fixture requests it. The re-point applies to every
request for the role in the step (Y46).

**`requires`.**

```yaml
- name: hipot
  test: tests/test_hv.py::test_hipot
  requires: [lid]                  # selecting `hipot` also runs `lid` (Y8, Y19)
```

A requirement is met only by PASSED or DONE; a skipped, failed or errored one → this step SKIPPED with a message naming it and how it ended (Y162); a later step, a cycle,
or a profile-skipped required step = load error (Y19).

**Wiring check.** A wiring or continuity check is an ordinary test step, no special feature (Y123): write the test, protect the run with `on_fail: stop` (Y20) and `requires:` on the steps that depend on it (Y8).

```yaml
- name: wiring_check
  test: tests/test_wiring.py::test_vin_reaches_dmm     # illustrative test
  on_fail: stop                    # Y20
- name: rail
  test: tests/test_rail.py::test_rail_within_spec
  requires: [wiring_check]         # Y8
```

The built-in identity checks at connect still run (Y41, Y96); the step covers only what those cannot prove, the signal path. Continuity/hardware checks runnable outside a sequence are ROADMAP Later (Y123).

### 3.9 Profile

**Before** (`examples/07-profiles/profiles/*.yaml`; each file shown; comments trimmed)

```yaml
# profiles/rail_family.yaml  (family base: no facets)
description: "Shared base for rail scenarios"
tests:
  test_rail_holds_across_input:
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
```
```yaml
# profiles/development.yaml
facets:
  test_phase: development
station_type: bench
extends: rail_family
tests:
  test_rail_within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
  test_rail_holds_across_input:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
```
```yaml
# profiles/production.yaml
facets:
  test_phase: production
station_type: bench
fixture: buck_3v3_bench
extends: rail_family
tests:
  test_rail_within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
  test_rail_holds_across_input:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
```
```yaml
# profiles/characterization.yaml
facets:
  test_phase: characterization
station_type: bench
verify_requires_limit: false
tests:
  test_rail_holds_across_input:
    sweeps:
      - {vin: [3.0, 3.3, 3.6, 4.0, 4.5, 5.0, 5.5, 6.0]}
```

**After** (`rail_family` disappears: its sweep now lives in `sequences/rail.yaml`, 3.7). One profile = one sequence (Y118).

```yaml
# profiles/development.yaml
sequence: rail                     # Y118; selects it (Y119)
test_phase: development            # Y35
stations: [bench_01]               # Y90; replaces `station_type: bench` (the 07 station definition, 3.5)
steps:                             # dict keyed by step_path in `rail` (Y118, Y95)
  within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
  holds_across_input:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
```
```yaml
# profiles/production.yaml
sequence: rail                     # Y118
test_phase: production
stations: [bench_01]               # Y90; the before had `station_type: bench`
fixture: buck_3v3_bench            # Y16, Y67
steps:
  within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
  holds_across_input:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
```
```yaml
# profiles/characterization.yaml
sequence: rail                     # Y118
test_phase: characterization       # shipped list [unit_serial_recorded] has no verify_limit_configured (Y124): replaces verify_requires_limit: false
stations: [bench_01]               # Y90
steps:
  within_spec:
    limits: {v_rail: null}         # Y79: removed; explicit null -> recorded, not judged (DONE), any phase (Y124)
  holds_across_input:
    sweeps:
      - {vin: [3.0, 3.3, 3.6, 4.0, 4.5, 5.0, 5.5, 6.0]}   # lists replace whole
    limits: {v_rail: null}
```
```yaml
# profiles/ci.yaml   (illustrative; `buck` = sequences/buck.yaml of 3.8)
sequence: buck                     # Y118
test_phase: development
mock_instruments: true             # Y73
auto_confirm: true                 # Y112: stand-ins are used
steps:                             # every key is a step_path in `buck` (Y118)
  lid_state:                       # one-segment path: a top-level step of buck
    auto_answer: "closed"          # plain value, one line (Y112, Y79)
  temp_points/rail:                # path through the call: the inner step (Y95)
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}   # replaces the step's limit entry whole (Y79)
```

A profile without `sequence:` (Y118, Y120), here with step settings keyed by plain-pytest test name; pytest selection (`-m 'not slow'`) stays on the command line (Y130) (illustrative):

```yaml
# profiles/quick.yaml
test_phase: development
steps:                             # keys: plain-pytest step paths or node ids (Y120)
  test_rail_within_spec:           # a test name; two tests of that name = load error naming the node ids
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
  tests/test_rail.py::TestIdle::test_idle_current:   # a node id
    skip: true                     # Y18
```

- `facets:` removed; `test_phase:` is the typed key, recorded on every run (Y17, Y35).
- `extends:` removed; a delta shared by two profiles but not in the sequence is repeated (Y7); repeating run settings across profiles is not significant (Y118).
- One profile, one sequence (Y118): `sequence:` is singular. It selects that sequence (Y119): `pytest --test-profile buck_characterization` runs buck; `--sequence X` with a profile bound to a different sequence = error naming both. The earlier `sequences: [...]` list and the name-wherever-it-runs keys are gone (Y118).
- Every `steps:` key is a `step_path` in the profile's sequence, so each key means exactly one known step: a bare name = a one-segment path from the top, `call/child` reaches inside a call (the same string as data `step_path`). An unresolved key = load error naming where it stopped; `profile show` lists what each key matched (Y118, Y94(1), Y95). No nested `steps:` inside an entry; the path string is the only spelling for depth (Y95).
- Profile `steps:` is a dict (an override layer is always a dict keyed by what it refers to) (Y89).
- A profile without `sequence:` carries run settings (`test_phase`, `stations`, `fixture`, `mock_instruments`, `auto_confirm`, `description`) and works with any sequence; `params:` there = load error (Y118). It may also have `steps:` keyed by plain-pytest step paths (test name, `Class/method`) or node ids (Y120). No profile carries pytest selection or `addopts:` (= load error naming `pytest.ini` / `pyproject.toml` or the command line, Y130).
- Profile `params:` set that sequence's interface defaults (Y74, Y118). Changing a called sequence's step everywhere it runs is done in that sequence (defaults/params, Y111, Y54), not in a profile (Y118).
- `stations: [...]` replaces `station_type:`: station definitions the profile may run on (one that `base:`s on a listed one counts); checked at run start, error names station and list; omitted = any; the station is still picked by hostname / `--station` (Y90).
- `verify_requires_limit` is gone; the phase brings the requirement `verify_limit_configured` (Y91, Y124). There is no profile `runner:` and no profile `addopts:` (Y129, Y130; amends Y92, Y128).
- `auto_confirm:` is the CI switch (Y112); `auto_answer:` / `auto_answers:` are plain-value step overrides (Y112, Y79).
- A profile may change any step field, `skip: true` (SKIPPED with reason), override `on_fail`, set `test_phase`/`fixture`. It may not add or reorder steps, skip a required step (error), or carry pytest options (Y18, Y130).
- A profile override of a prompt step's dialog replaces the whole `prompt:` value; only `auto_answer` sits outside it as a plain step-level value (Y113, Y79).
- Override grain: a keyed map (`limits`, `params`, `prompts`) merges by key; a named entry replaces whole (cannot change only `high`); unnamed entries untouched; `name: null` removes (Y79). Hence the sequence supplies a default limit for the profile to replace (every target must exist, Y18).
- Phase of a run: profile `test_phase` → `--test-phase`/`TESTERKIT_TEST_PHASE` → `development`; a profile plus a different flag = error (Y18 C6, Y35). Demotion to `development` (dirty git, mocks) stays; no reason field is recorded (Y50).
- Selection: `--test-profile <name>` (or `default_profile`) (Y17); profiles present but none selected = run with no profile plus a tip line (Y132); the sequence follows (`--sequence` → the profile's `sequence:` → `default_sequence` → none, Y119; full order in 3.11).
- `testerkit profile list [--test-phase] [--sequence]` and `profile show <name>` (Y136) print resolved values with their origin (Y18 C5; `--test-phase` per Y35). `show` has no `--sequence`: a bound profile names its sequence; a sequence-less profile shows plain-run matches and unmatched keys (Y118, Y120, Y125).
- A profile picks the phase; it cannot change the phase's requirement list (Y124). Phase-level guardband was dropped; guardband lives on the limit as `guardband_pct` (Y82).

### 3.10 What `testerkit init` writes

Today (`src/testerkit/init.py`, `src/testerkit/cli/project.py`):

| Tier | Writes today |
|---|---|
| `bringup` | dirs `tests/`, `reports/`; `pyproject.toml`; `tests/conftest.py` (MagicMock `dmm`/`psu`); `testerkit.yaml` (`name:` only); `.gitignore`, `README.md`, `.vscode/`; `tests/test_smoke.py` + sidecar `tests/test_smoke.yaml` |
| `bench` | bringup's base plus dirs `parts/ stations/ fixtures/ instruments/`; `stations/starter_station.yaml`; `parts/example_part.yaml`; `fixtures/example_fixture.yaml`; per-role asset files `instruments/psu.yaml`, `instruments/dmm.yaml`; `tests/test_example.py` (inline `testerkit_sweeps` + `testerkit_limits` markers); `testerkit.yaml` with `data_dir`, `default_station`, `default_fixture`, `mock_instruments: true`; `pyproject.toml` `addopts = "-v --station=starter_station --mock-instruments --uut-serial=STARTER001"` (the `bringup` tier's `pyproject.toml` is the base) |
| `factory` | as read from the code, `--tier factory` writes only the base scaffold: the starter files are written when `tier == "bench"` or `--starter`, and no code writes profiles. The CLI help and docstring say "bench + profiles" |

After (Y85): tiers `bringup` / `bench` / `factory` keep their names; each passes
`pytest` on a fresh clone with no hardware. Nothing is written to `assets/` and
no project instrument definitions; per-role asset files and sidecars are no
longer written.

`bringup`

```yaml
# testerkit.yaml
name: my_project
mock_instruments: true             # level 0 (Y85)
```
`tests/test_example.py` with inline `@pytest.mark.testerkit_limits(...)`,
mock fixtures in `tests/conftest.py`. No sidecar. First `pytest` prints
`Running without a sequence.` (Y30, Y85).

`bench` = bringup plus

```yaml
# testerkit.yaml
name: my_project
data_dir: data
mock_instruments: true
default_fixture: example_fixture
default_sequence: example          # Y85
                                   # no default_station: one station file = the only one (Y96)
```
```yaml
# stations/starter.yaml
instruments:
  psu: {type: psu, definition: generic_psu, mock: true}
  dmm: {type: dmm, definition: generic_dmm, mock: true}
```
```yaml
# fixtures/example_fixture.yaml
parts: [example_part]
connections:
  vout_measure:                    # no inner `name:` (Y103)
    uut_pin: TP_VOUT
    instrument_role: dmm
    instrument_channel: ch1
    instrument_terminal: hi
    function: dc_voltage
```
```yaml
# sequences/example.yaml             # one step
steps:
  - name: output_voltage
    test: tests/test_example.py::test_output_voltage
```
```yaml
# parts/example_part.yaml            # today's init file, trimmed (descriptions dropped), minus `id:` (Y64)
name: Example Part
pins: {TP_VOUT: {designator: TP1, net: VOUT_3V3, type: signal}}   # `designator:` was `name: TP1`, `type:` (Y114); no inner `name:` (Y103)
characteristics:
  output_voltage:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands: [{value: 3.3, accuracy: {pct_reading: 2.0}}]
```

`factory` = bench plus

```yaml
# profiles/production.yaml
test_phase: production
# profiles/characterization.yaml
test_phase: characterization
```
```yaml
# testerkit.yaml (added)
phases:
  production:
    require:                                  # all five, one comment per line (Y124, Y85)
      - unit_serial_recorded                  # each unit's serial known before step 1, else the run does not start
      - fixture_serial_recorded               # a serialized fixture's serial scanned or reported, else the run does not start
      - instruments_in_calibration            # every non-mocked instrument has a calibration record not past due
      - measurements_linked_to_spec           # with a part in use, every measurement names a characteristic or pin, else that test FAILED
      - verify_limit_configured               # a verify() with nothing configured = step ERRORED
```

- `stations/starter_station.yaml` (`id: starter_station`) → `stations/starter.yaml` (no `id:`) (Y64, Y85). Role entries carry `type`, `definition` (→ shipped definitions), `mock: true`; `mock_config` is unchanged (Y73) and omitted above for brevity.
- Placeholder resource names such as `TCPIP::192.168.1.100::INSTR` would be `resource_name:` if kept (Y57); illustrative placeholders stay (Y87).
- `fixtures/example_fixture.yaml`: `part_id` → `parts:` (Y69); `instrument:` → `instrument_role:` (Y60); no `stations:` = any station (Y100).
- Today the `bringup` tier writes `tests/test_smoke.py` + `test_smoke.yaml`; `init` writes `tests/test_example.py` with inline markers and no sidecar (Y85, Y87). The one-step `sequences/example.yaml` shown above restates nothing; Y85 says only "one-step sequence", so the markers stay in code (cascade: code default < sequence, Y15).
- Starter `pyproject.toml` (bench tier; only it writes `addopts` today): `addopts` drop `--station=starter_station` (one station used automatically, Y96) and `--uut-serial=STARTER001` (development needs no serial: its shipped list has no `unit_serial_recorded`, Y124, Y113); `-v --mock-instruments` stay unchanged (Y113 does not mention them).
- The `factory` profiles above carry the phase only; each has no `sequence:` here, so it works with any sequence (Y118).
- Selection on a fresh `bench` clone: one station file, one fixture file, one sequence; the session lines are in 3.11 (Y96).

---

### 3.11 Selection, start to finish

One rule per kind (Y96): **explicit flag → what the hardware says →
`default_<kind>` → the only one that exists → stop.** "Only one" applies to
hardware (part, station, fixture), never to instructions (sequence, profile).
Every choice is announced in one session line naming what and why (flag /
hostname / default / only one). Adding a second file never changes an answer
silently: the command becomes an error listing the files and the fix.

| Kind | Order |
|---|---|
| Part | `--uut-part-number` → unit-reported part number → (no default: it would mislabel units) → the only part file (Y31) |
| Station | `--station` / `--station-serial` → hostname match (asset record) → `default_station` → the only station definition → error |
| Fixture | `--fixture` → profile `fixture:` → `default_fixture` → no step needs one: no fixture → a step needs one: the only fitting definition; several = ask (operator UI) or error listing them (development); none = error. A scan never selects a definition (Y67) |
| Sequence | `--sequence` → the profile's `sequence:` → `default_sequence` → no sequence (plain pytest run, tip). `--sequence` with a profile bound to a different sequence = error naming both (Y118, Y119). `--sequence` with test paths / `-k` / `-m` narrows the sequence to the matching steps plus their `requires:`; session line `sequence buck, narrowed by tests/test_rail.py` (Y137) |
| Profile | `--test-profile` → `default_profile` → never auto |

The log fixes the content of the session line (what and why), not its exact
wording; the lines below are illustrative.

**1. One-file project** (one part, one station, one fixture, one sequence;
`testerkit.yaml` has only `default_sequence`):

```
$ pytest
part:     buck_3v3   (the only part file)
station:  bench_01   (the only station definition)
fixture:  buck_3v3_bench   (the only fixture that fits; steps use connections)
sequence: rail   (default_sequence)
profile:  none
```

**2. A second fixture is added** (`fixtures/buck_3v3_bench_hv.yaml`). Nothing
silently picks one; the command fails and names the files and the fix:

```
$ pytest
error: 2 fixtures fit part buck_3v3 on station bench_01 and a step needs one:
  buck_3v3_bench, buck_3v3_bench_hv
  pass --fixture <id>, or set default_fixture in testerkit.yaml
```

In the operator UI the same case asks the operator to choose; in
development it is this error (Y96, Y32).

**3. Production bench** (the 3.5 second-bench layout: design `bench`, hostname
matches an asset record; profile `production` brings the fixture and its sequence;
`testerkit.yaml` has `default_profile`):

```
$ pytest
part:     buck_3v3   (unit reported DEMO-BUCK-3V3)
station:  bench   (hostname FT-PC-02, asset bench_02)
fixture:  buck_3v3_bench   (profile production)
sequence: rail   (from profile production)
profile:  production   (default_profile)
```

With flags the "why" changes, nothing else: `--station bench` →
`station: bench   (--station)`; `pytest --no-sequence` → a plain pytest run
with the tip (with a profile bound to a sequence: error naming the profile, Y125); `--no-test-profile` skips `default_profile` (Y97).

Code today (Y96): part already follows this (`_autodiscover_part`); fixture
uses a lone file without a fit check or announcement (`find_fixture_file`);
the station single-file step is new (`find_station_file`).

---

## 4. Results: before and after

Only renamed, added or removed columns are shown. Before = `RUN_ROW_SCHEMA`,
`_MEASUREMENT_STRUCT`, `_INSTRUMENT_STRUCT` in `src/testerkit/data/schemas.py`.
Values are illustrative. No read adapter; the schema stamp moves to the next
pre-1.0 epoch and old data is not kept (Y52). Vector columns and the IO struct
are unchanged by any row.

### 4.1 Run row (`record_type = run`)

Run on the second bench (asset `bench_02`, 3.5), a `production` profile bound to `sequence: buck` (a different, buck-bound profile than 3.9's rail-bound `profiles/production.yaml`; one profile, one sequence, Y118).

```yaml
# before
part_id: buck_3v3
station_id: bench_01
station_type: bench
station_hostname: FT-PC-02
fixture_id: buck_3v3_bench
test_phase: production
```
```yaml
# after
part_definition: buck_3v3           # Y64
station_definition: bench           # Y64
station_serial_number: "02"         # Y64 (from the asset record)
station_hostname: FT-PC-02          # kept (Y64)
station_location: Line 2, bay 2     # kept; filled from the asset (Y64)
fixture_definition: buck_3v3_bench  # Y64
fixture_serial_number: FX-0007      # Y45
uut_identity_source: entered        # Y108: reported | entered | config (new column)
sequence_id: buck                   # Y36; empty on a bare run
profile_id: production              # Y36; empty on a bare run
test_phase: production              # kept (Y35)
# new, filled only when set on the definition (Y66):
# station_manufacturer, station_model, fixture_manufacturer, fixture_model
# removed: part_id, station_id, station_type, fixture_id
```

- Kept: `uut_part_number`, `uut_revision`, `uut_serial_number`, `uut_lot_number`, `part_name`, `part_revision`, `station_name`, `machine_id`, `operator_id`, `operator_name` (Y64, Y66, Y80).
- Latest key: `(uut_part_number, uut_serial_number, test_phase, sequence_id)` (Y83). Today's partition is `(uut_serial_number, part, station, phase)` (`analysis/measurements_query.py:490-505`; a second partition by `uut_serial_number` only at :631); sequence is added and station removed. First = earliest (first-pass yield), latest = newest (final yield); an empty `sequence_id` forms its own group.
- `uut_identity_source`: `reported` = the unit's driver said it; `entered` = scanned, typed or flag; `config` = copied from the part file because the unit said nothing (the copy is still needed: Y83 groups by `uut_part_number`) (Y108, completes Y66's "marked as copied"). Same pattern as the instrument entry's `identity_source` (Y43).

### 4.2 Step rows

Before: one step row for a function in `examples/07-profiles/tests/test_rail.py`.

```yaml
step_name: test_rail_within_spec
step_path: test_rail_within_spec
step_node_id: tests/test_rail.py::test_rail_within_spec
step_module: test_rail
step_file: /abs/path/tests/test_rail.py
step_class: null
step_function: test_rail_within_spec
step_markers: <joined marker names>
step_index: 0
step_retry: 0
```

After: the sequence `buck` from 3.8 (a prompt step, a call, an inner step).

```yaml
# prompt step
step_name: lid
step_path: lid
step_type: prompt                    # Y75, Y76
step_target: "Close the lid, then continue"   # a prompt step's message text (Y87)
# sub-sequence group row
step_name: temp_points
step_path: temp_points
step_type: sequence
step_target: temp_points             # the called sequence (Y76)
# inner test step, one per outer vector (temp = -10, 25, 70)
step_name: rail
step_path: temp_points/rail          # names through the call; same string profiles use (Y21, Y76)
step_type: test
step_target: tests/test_rail_temp.py::test_rail_at_temp
vector_outer_index: 0                # unique key (step_path, step_retry, vector_outer_index) unchanged (Y76)
# a bare-pytest class method keeps today's path
step_name: test_idle_current
step_path: TestIdle/test_idle_current
step_type: test
step_target: tests/test_rail.py::TestIdle::test_idle_current
# the class's own group row in the same plain pytest run (Y134 (4))
step_name: TestIdle
step_path: TestIdle
step_type: sequence
step_target: tests/test_rail.py::TestIdle
```

- `step_node_id` → `step_target`; new `step_type` (Y76). `step_module`, `step_file`, `step_class`, `step_function` are dropped: pieces of the node id, writers only (Y76).
- `step_name` = the name exactly as written; bare pytest keeps function/class name (Y76).
- Kept: `step_index`, start/end, `step_retry`, `step_markers`, outcome (Y76).
- `step_type` is extensible for future setup/cleanup/action types (Y75).
- Strongest case against, recorded in Y76: `step_target` means three things by `step_type`; grouping by file needs a string split; bare pytest keeps today's same-function-name collision across modules.
- A prompt step's answers: output `{name: lid_state, value_type: text, value_text: "closed"}` on the step; the judged number `chamber_actual` also lands as a measurement of that name (Y75).

### 4.3 `instruments[]` entry

```yaml
# before (one of the duplicated entries; a5814fd3 held [psu, dmm, psu, dmm])
name: psu
id: psu                              # repeats the role today
driver: drivers.PSU
resource: TCPIP::192.168.1.101::INSTR
protocol: visa
manufacturer: Generic
model: PSU
serial_number: SIM-PSU-001
firmware: "1.2"
cal_due: "2027-01-01"
cal_last: "2026-01-01"
cal_certificate: CAL-PSU-2026-001
cal_lab: In-house
mocked: false
```
```yaml
# after: one entry per role (Y42)
role: psu                            # was name (Y52, Y60)
definition: generic_psu              # was id (Y52, Y60)
driver: drivers.PSU
resource_name: TCPIP::192.168.1.101::INSTR   # was resource (Y57)
protocol: visa                       # stays (Y87)
manufacturer: Generic                # instance fields bare (Y52)
model: PSU
serial_number: SIM-PSU-001
firmware: "1.2"
cal_due: "2027-01-01"
cal_last: "2026-01-01"
cal_certificate: CAL-PSU-2026-001
cal_lab: In-house
connected: true                      # new: true | false, observed state (Y115, was Y42's declared → observed); independent of identity_source
identity_source: reported            # new: reported | config | none (Y43; value `instrument` became `reported`, Y108)
cal_source: config                   # new: reported | config | none (Y43, Y109)
mocked: false
```

- Both events stay in the append-only log: run start = declared (definition → role → asset); connect = live identity + asset by live serial. The run row's entry takes each field's latest non-empty value (Y42).
- `identity_source: config` = a pin existed but nothing reported; `none` = no report and no pin (Y61). `cal_source: reported` only when the driver has the optional attribute `cal_due` (Y84, Y109); a conflict with the asset record stops the run when `instruments_in_calibration` is required (Y44, Y124).
- `connected: true` after connect; a run that stops before connect keeps the declared entry with `connected: false`; `identity_source: config` + `connected: true` = connected but cannot report identity (Y115).
- No `asset_id`; identity is manufacturer + model + serial_number (Y43).
- Identity-check detail goes in the existing, never-emitted `IdentityVerified` event (Y43).

### 4.4 Measurement record

```yaml
# before (_MEASUREMENT_STRUCT)
name: v_rail
characteristic_id: rail_3v3
spec_ref: ...
uut_pin: TP_VOUT
fixture_connection: vout_measure
instrument_name: dmm
instrument_resource: TCPIP::192.168.1.102::INSTR
instrument_channel: "1"
```
```yaml
# after
name: v_rail
characteristic: rail_3v3             # Y77
spec_ref: ...                        # kept (named exception, Y80)
uut_pin: TP_VOUT
fixture_connection: vout_measure
instrument_role: dmm                 # was instrument_name (Y52, Y58, Y60)
instrument_channel: "1"              # kept (Y58)
# removed: instrument_resource — read it from instruments[role] (Y58)
```

- `limit_low`, `limit_high`, `limit_nominal`, `limit_comparator` unchanged (Y24).
- Unique key in data = `part_definition` + `characteristic` (Y77).
- Measurements carry references only; everything about an instrument lives once per run in `instruments[]` (Y58).

### 4.5 Events

```yaml
# before: InstrumentConnected
role: dmm
instrument_id: dmm                   # repeats the role today (same as the run entry)
resource: TCPIP::192.168.1.102::INSTR
serial: MY53001234
# after
role: dmm
definition: generic_dmm              # Y52 ("same renames on the event"), Y60 (implied name); the value is the definition id, no longer the role
resource_name: TCPIP::192.168.1.102::INSTR   # Y57
serial_number: MY53001234            # Y52 bare instance field; run entry uses `serial_number` (Y87)
```

Other events (Y113):

```yaml
# before: RunStarted
part_id: buck_3v3
station_id: bench_07
station_type: bench
fixture_id: buck_3v3_bench
# after
part_definition: buck_3v3            # Y113, Y64
station_definition: bench            # Y113, Y64 (bench_07 is an asset, 3.4)
station_serial_number: "07"          # Y64 (implied RunStarted field, see 2.1)
fixture_definition: buck_3v3_bench   # Y113, Y64
fixture_serial_number: FX-0007       # Y45: new RunStarted field
sequence_id: buck                    # Y36 (implied)
profile_id: production               # Y36 (implied); the buck-bound production profile of 4.1 (Y118)
uut_identity_source: entered         # Y108 (implied)
                                     # station_type dropped (Y113, Y64)
                                     # station_/fixture_manufacturer, _model: when set on the definition (Y66, implied)
```

- `InstrumentDisconnected` / `CalibrationWarning`: `instrument_id` → the instrument entry's `role`, `definition`, `serial_number` (Y113).
- Step events: carry `step_type` / `step_target`; the code-identity fields (`node_id`, `file`, `module`, `class_name`, `function`) are dropped (Y113, Y64, Y76).
- `TESTERKIT_UUT_RESOURCE` (set per site) → `TESTERKIT_UUT_RESOURCE_NAME` (Y113, Y87, Y101).

Channel events (Y102). Channels can stream with no run, so the source is kept
on the channel itself:

```yaml
# before: ChannelStarted / ChannelDescriptor  (data/events.py ~790, data/channels/models.py:61)
# (`method` is on ChannelStarted only; ChannelDescriptor has no `method`)
channel_id: dmm_v_rail
instrument_role: dmm
method: measure_dc_voltage
resource: TCPIP::192.168.1.102::INSTR
# after
channel_id: dmm_v_rail
instrument_role: dmm
source_method: measure_dc_voltage    # was method; the word samples already use (Y102)
instrument_resource_name: TCPIP::192.168.1.102::INSTR   # was resource (Y102); null for stream() / channels.write / daemon writes
```

Every `*_source` field now uses one value set (Y108, Y109): `identity_source`
and `cal_source` = `reported | config | none`; `uut_identity_source` =
`reported | entered | config`. Run data only; nobody types it.

`resource_name` inventory (Y57, Y101, Y102): role `resource_name`; fixture/site
`uut_resource_name`; run `instruments[].resource_name`; measurement none (Y58);
instrument events `resource_name` (incl. `InstrumentSet`, `InstrumentConfigure`, `InstrumentReserved`, `InstrumentReleased`, 2.10); cloud files `resource_name`; channels
`instrument_resource_name`. Discovery plugin `get_info(resource)` →
`get_info(resource_name)` (Y102).

---

## 5. Concept renames in prose

| Old words | New words | Row |
|---|---|---|
| catalog, catalog entry, `catalog_ref` | instrument definition (file in `instruments/`); role key `definition:` | Y59, Y60 |
| unit record, instrument asset file (`instruments/<role>.yaml`) | asset: one physical unit (instrument, fixture or station), in `assets/` | Y59, Y60, Y65 |
| station type, station-type template | station definition; a variant builds on it with `base:`; "family" = a definition others `base:` on (prose only) | Y37, Y56, Y63, Y69 |
| a bench / concrete station file | station asset (a physical copy of a definition) | Y62, Y64 |
| role, type, definition, asset | four words, one job each: role = the test's named need; type = instrument class (category only); definition = the exact model file; asset = one physical unit | Y60 |
| `instruments:` map in a station | still `instruments:`; each key is a role (the owner rejected bare `roles:` and `instrument_roles:`) | Y60 |
| "id" of a definition | file name; no `id:` key; unique per kind in a project; a duplicate, including shadowing a shipped definition, = load error | Y64 |
| `<kind>_id` run columns | `<kind>_definition` + `<kind>_serial_number` for hardware (where "id" would not say design vs copy) | Y64, Y80 |
| naming rule | `_id` = generated or assigned outside, or a config file's file name; `name` = what a person named it (a label if the thing has a file, the reference if not); a reference to an entry inside a file = entry kind with owner in front (`uut_pin`, `fixture_connection`, `instrument_role`, `characteristic`); prefix names the thing described; nested fields bare; industry words stay whole | Y52, Y76, Y77, Y80 |
| gate, confirm, `gate:` | prompt step (`prompt:`); judged by a singular `limit:` | Y75 |
| sidecar | the sequence (a one-step sequence for one test) | Y15 |
| facet | removed; `--test-profile` (its `sequence:` selects the sequence) / `--sequence`, typed `test_phase:` | Y17, Y35, Y119 |
| profile `extends` | removed; shared part moves to the sequence step | Y7 |
| `address` / bare `resource` | `resource_name`: the string a driver uses to reach a device | Y57 |
| params / inputs / conditions | `params` = what a step gives a test (config); `inputs` = what the run records; `conditions` = spec side only (band `when:`) | Y53 |
| `sweeps` / vectors | `sweeps` = the loop definition; vectors = the expanded rows (not "points") | Y3 |
| `id` of a step | step `name` | Y76 |
| phase | `test_phase` everywhere (never bare `phase`) | Y35 |
| guardband (phase level) | dropped; guardband lives on a limit | Y82 |
| machine-local station settings | project files written by `station setup`; only `machine_id` stays machine-wide; `.testerkit/` is tool state | Y33, Y62 |
| `lookup` / `steps` limits | bands (covered subsets) | Y81 |
| "calibration" in a unit record | asset `cal_*` fields, optionally reported by the driver (`cal_due` attribute), checked when `instruments_in_calibration` is in the phase's `require:` | Y44, Y65, Y84, Y124 |
| UUT / unit / part | UUT / `uut_` = the unit under test and its connection points; unit = the physical thing (never a file); part = the definition; `uut_*` columns stay | Y64, Y66, Y80 |
| equipment vs product natural keys | equipment = manufacturer + model (+ revision); product = part_number + revision | Y66 |
| list vs dict | list when position means something or items have no name (sequence `steps:`, `sites:`, bands, sweep layers); dict when items are named and position means nothing (`params`, `limits`, `prompts`, `instruments`, `connections`, `pins`, `characteristics`, `phases`, `dimensions`, `units`, profile `steps:`); an override layer is always a dict keyed by what it refers to | Y89 |
| step name vs step path | name = identifier you write, unique per level, no `/`; path = names through calls with `/` (`temp_points/rail`), the same string as data `step_path`; profile `steps:` keys are always paths (a bare name = a one-segment path) | Y88, Y95, Y118 |
| step `description` | free text beside the name; never referenced; not in run data | Y110 |
| `name:` inside a dict entry | gone: the key is the name | Y103 |
| `*_source` | where a value came from: `reported` (the driver said it) / `entered` (typed or scanned; units only) / `config` (copied from a file) / `none` | Y108, Y109 |
| selection | one rule per kind: flag → what the hardware says → `default_<kind>` → the only one that exists → stop; "only one" for hardware, never for instructions; always announced | Y96 |
| phase policy | `phases.<phase>.require: [...]` (five named requirements, shipped defaults per phase), repo-wide; profiles pick the phase, cannot change its list; retired: `calibration`/`limits`/`traceability` keys | Y93, Y124 (amends Y44, Y91, Y98) |
| one profile, one sequence | profile `sequence:` (singular) selects the sequence; `steps:` keys are step paths in it; without `sequence:` a profile is run settings (+ plain-pytest `steps:`, Y120; no pytest selection, Y130) | Y118, Y119, Y120 |
| connection uniqueness | one connection per (pin, function) per site; ambiguity = error | Y121 |
| wiring check | an ordinary test step with `on_fail: stop` + `requires:` on dependents | Y123 |
| stand-ins (CI) | `auto_confirm` = switch; `auto_answer` / `auto_answers` = values | Y112 |
| profile `stations:` | stations the profile may run on; a check, not a selector | Y90 |
| pytest options | no `runner:` key anywhere and no profile `addopts:` (a profile containing `addopts:` = load error naming `pytest.ini` / `pyproject.toml` project-wide, the command line per run). The only pytest-related key: step / sequence-default `marks:` (plugin marks only, reference "escape hatches" only; config marks beat decorators for single-valued marks). Nothing pytest-related in `testerkit.yaml` | Y127, Y128, Y129, Y130, Y131 |
| profile selection | `--test-profile` / `default_profile`; profiles present but none selected = no profile + tip line | Y132 |
| resource name | the string a driver uses to reach a device: `resource_name`; `uut_resource_name` for the unit; `instrument_resource_name` on channels | Y57, Y101, Y102 |
| `scaffold` | retired; "scaffold" now means only the `testerkit init` skeleton; instrument definition `datasheet:` present = checked | Y106 |

---

## 6. Open items

Where the log is silent, ambiguous, or two rows disagree. Nothing below was
decided by this document. Items 1-17 of the earlier version of this section
are resolved (map below); the list that follows is what is still undecided.

**Resolved (old item → row).** 1 profile `steps:` shape → Y89, Y94, Y95.
2 `station_type` → Y90; `verify_requires_limit` → Y91; `runner:` → Y92 (superseded by Y129, Y130: no `runner:`, no profile `addopts:`).
3 sequence defaults → Y111. 4 `default_station` → Y96; `--no-test-profile` →
Y97; `--strict-traceability` → Y98. 5 `dimensions:`/`units:` → Y99; phase
policy keys → Y91, Y98. 6 fixture `uut_resource` → Y101; connection `name:` →
Y103; omitted lists → Y100. 7 `supported_phases` → Y104; role fields → Y105;
`scaffold` → Y106; asset `options` → Y107. 8 `protocol`/`driver`,
`serial_number` → Y87; `*_source` values → Y108, Y109. 9 prompt `step_target`
→ Y87. 10 unit "copied" mark → Y108. 11 part fallback → Y87. 12 CLI/MCP
names, env vars → Y87. 13 class names → Y87. 14 `auto_answer` placement →
Y112. 15, 16, 17 → Y87 (placeholders stay; `test_example.py`; canonical
`type:` names).

**Resolved by Y113-Y116.** Part pin label → Y114 (`designator:`). Events other
than channels, Y42's state field → Y113, Y115 (`connected`). Prompt step key
list, profile override of a prompt dialog, starter `addopts`, session-line
wording, `TESTERKIT_UUT_RESOURCE` → Y113. Shipped package folder → Y116.

**Resolved by Y117-Y124.** Machine/tool state, command-line tier, Python generators (deferred) → Y117. One profile = one sequence → Y118; sequence selection → Y119; profiles without a sequence → Y120. Connection uniqueness → Y121; sites → Y122; wiring check → Y123; phase policy and the three limit states → Y124.

**Resolved by Y125-Y128.** Former items 1-5 of the open list: 1 `InstrumentReserved` / `InstrumentReleased` `instrument_id` and the `InstrumentSet` / `InstrumentConfigure` field name -> Y125. 2 `station validate` -> Y126. 3 `testerkit.yaml` inline `profiles:` and top-level `runner:` -> Y127. 4 `--no-sequence` with a sequence-bound profile -> Y125. 5 `profiles show <name> --sequence` -> Y125. Y128 also reshaped profile `runner:` (`addopts` only) and step `runner.marks`; superseded by Y129 (flat `addopts:` / `marks:`) and then Y130 (no `runner:`, no profile `addopts:`; only step / sequence-default `marks:`; Y131 marks precedence).

**Resolved by Y129-Y132.** Pytest-runner settings → Y129, Y130 (Y130 wins). Marks vs decorators → Y131. Profiles present but none selected → Y132.

**Resolved by Y133-Y137.** Discovery plugin shape (two base classes, no `kind`) → Y133. File-record `resource` → `instrument_resource_name`, vector events and `StepsDiscovered` keys, a class's group row, HTTP routes → Y134. Observer "protocol" → "driver library" → Y135. CLI group spelling → Y136. `--sequence` with test paths / `-k` / `-m` → Y137.

**Still undecided:** none.
