# Config redesign: before and after

Illustration of the decided redesign. Nothing here is a new decision. Source of
truth: the decision log `sequences-and-yaml.md` (rows Y1–Y86; later rows win)
and `config-design.md` (as of Y49). Where the log is silent or two rows
disagree, the example stops and the gap is listed in section 6.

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
| `src/testerkit/catalog/generic/` → shipped instrument library | folder | Y59 (implied) | package folder name not stated |
| `stations/types/` → removed | folder | Y37 | a design is a station file; benches use `base:` |
| `tests/<module>.yaml` sidecar → removed | file kind | Y15 | replaced by a (one-step) sequence |
| ← new `sequences/<id>.yaml` | file kind | Y14 | `pytest --sequence <id>` |
| ← new `assets/` for fixture and station copies | folder | Y59 | one folder, three kinds |
| profile `extends:` and family profiles → removed | key | Y7 | shared part moves into the sequence step |
| profile `facets:` → removed | key | Y17 | |
| `~/.testerkit/config.yaml` station setting and `.testerkit/local.yaml` bench facts → removed | file | Y62 | never built; bench facts live in project files |
| `id:` key on every definition (part, catalog entry, fixture, station) → removed | key | Y64 | file name is the id; duplicates = load error |
| subfolders inside a kind folder ← new (free) | layout | Y59 | id = file name, unique per kind |

### 2.2 `testerkit.yaml`

| Old → New | Kind | Row | Note |
|---|---|---|---|
| ← new `default_sequence` | key | Y21, Y85 | applies when no test paths are given |
| ← new `phases:` (`<phase>: {calibration: warn\|required}`) | key | Y26, Y44, Y82 | `guardband_pct` and `tur_min` were added by Y26 then dropped by Y82; only `calibration` is specified today |
| ← new `dimensions:` and `units:` | key | Y24, Y25, Y72 | project-added names/units; shape not specified (section 6) |
| `mock_instruments` stays; profiles may also set it | key | Y73 | whole-run order in Y73 |
| `default_profile`, `default_fixture`, `required_inputs` stay | key | Y17, Y67, Y32 | `default_station`: see section 6 |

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
| ← new `roles: {<test role>: <station role>}` on a step | key | Y46, Y60 | old dormant key was `aliases:` |
| `sweeps:` keeps its name; allowed on test step, call, whole sequence | key | Y3, Y6, Y12 | |
| `{linspace: [a, b, n]}` → `{linear: {start, stop, count}}` | generator | Y11 | |
| `{arange: [a, b, s]}` → `{linear: {start, stop, step}}` | generator | Y11 | both ends included; non-landing step = load error |
| `{logspace: ...}`, `{geomspace: ...}` → `{logarithmic: {start, stop, count}}` | generator | Y11 | real values, not exponents |
| `repeat` → `{repeat: {value, count}}` (named args) | generator | Y11 | |
| YAML `range`, positional-list form, `"a:b:c"` strings → removed | generator | Y11 | old names error with the replacement |
| `testerkit_sweeps` etc. markers unchanged | marker | Y49 | test-code pass later |

### 2.4 Limits, bands, prompts

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `min` / `max` → `low` / `high` (+ `comparator`) | key | Y22, Y24 | limits, band `when:`, instrument `range:` |
| `above` / `below` → removed | key | Y22 | |
| limit `characteristic_id` → `characteristic` | key | Y77 | today the model has both; one name remains |
| limit forms `lookup:` and `steps:` → removed (use bands) | key | Y81 | declared, never wired today |
| limit form `expr:` → deferred | key | Y81 | ROADMAP Later |
| limit form `callable:` stays | key | Y81 | |
| bands: ordered, first match → covered subsets, innermost wins | semantics | Y23 → Y34 | partial overlap = load error |
| prompt `prompt_type: input` → `text` | value | Y75 | |
| ← new `prompt_type: number`, `unit`, singular `limit:`, `auto_answer:` | key | Y75 | |
| `PromptConfig` keeps its class name | class | Y75 | |
| tolerance shape `{nominal, tolerance_pct \| tolerance_abs}` | shape | Y22 | code names kept |

### 2.5 Profile

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `facets: {test_phase: X}` → `test_phase: X` | key | Y17, Y35 | `test_phase` everywhere; never bare `phase` |
| `tests:` (by test function name) → `steps:` (by step name or path) | key | Y18, Y51, Y76 | shape of the container: section 6 |
| ← new `sequences: [...]` | key | Y16, Y18 | scope; required when `steps:` is present |
| ← new `params:` | key | Y74 | sets sequence interface values |
| ← new `mock_instruments:` | key | Y73 | |
| ← new `skip: true` on a step override | key | Y18 | SKIPPED with reason |
| `station_type:` → ? | key | Y56 vs Y64 | open, section 6 |
| `fixture:` stays | key | Y16, Y67 | |
| `verify_requires_limit`, `runner:` → ? | key | none | open, section 6 |

### 2.6 Station, instrument roles

| Old → New | Kind | Row | Note |
|---|---|---|---|
| station `station_type:` → `base:` | key | Y37, Y56, Y63 | `base:` links definitions only |
| station `hostname:`, `location:` → asset record only | key | Y64, Y65 | |
| role `catalog_ref:` → `definition:` | key | Y60 | replaces Y39 `model:` and Y43 `instrument_id:` |
| role `resource:` → `resource_name:` | key | Y57 | passed to the driver unchanged |
| ← new role `serial_number:` (optional pin) | key | Y39, Y61, Y62 | `serial:` in Y39, `serial_number` from Y61 on |
| role `type`, `driver`, `mock`, `mock_config`, `channels` stay | key | Y60, Y40, Y73 | `type` omittable when `definition` gives it |
| `StationType`, template `InstrumentConfig`, `validate_station_against_type` → removed | class | Y37 | |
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
| `id`, `protocol`, `driver`, `resource`, `catalog_ref` → removed | key | Y38, Y65 | belongs to the bench role |
| `calibration.due_date` → `cal_due` | key | Y65 | same name as run `instruments[]` |
| `calibration.last_cal` → `cal_last` | key | Y65 | |
| `calibration.certificate` → `cal_certificate` | key | Y65 | |
| `calibration.lab` → `cal_lab` | key | Y65 | |
| ← new `location` | key | Y65 | |
| ← new station asset: `hostname`, `instruments.<role>.{resource_name, serial_number}` | key | Y62, Y65 | |
| ← new active fixture asset: `resource_name` | key | Y65 | |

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
| `scaffold: true` → ? | key | Y68 | open, section 6 |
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
| ← new `instruments[].identity_source`, `cal_source` (`instrument\|config\|none`) | nested field | Y43 | |
| `instruments[]`: one entry per role, field-level cascade | semantics | Y42 | today duplicates (`[psu, dmm, psu, dmm]`) |
| event `InstrumentConnected.instrument_id` → `definition` | event field | Y52, Y60 (implied) | |
| event `InstrumentConnected.resource` → `resource_name` | event field | Y57 | |
| event `MeasurementRecorded` mirrors the measurement columns | event field | Y52, Y58, Y77 (implied) | `instrument_name`, `instrument_resource`, `characteristic_id` |
| demotion-reason field → not added | none | Y50 | derivable from `git_commit` ending `-dirty` + `instruments[].mocked` |

### 2.11 CLI flags, env, commands

| Old → New | Kind | Row | Note |
|---|---|---|---|
| `--part` → removed (errors naming `--uut-part-number`) | flag | Y31 | |
| ← new `--sequence <id>` | flag | Y14, Y17 | |
| ← new `--fixture-serial` | flag | Y45 | env name: section 6 |
| ← new `--station-serial` | flag | Y64 | |
| `--guardband` → removed | flag | Y82 | |
| facet flags / `--no-test-profile` → removed / unspecified | flag | Y17 | `--test-profile`, `--test-phase` stay |
| `--uut-serial`, `--uut-part-number`, `--uut-revision`, `--operator`, `--station`, `--fixture` stay | flag | Y36, Y31 | shortened forms allowed |
| `testerkit station init` → `testerkit station setup` | command | Y68 | |
| `testerkit station update` → folded into `station setup` | command | Y68 | |
| `testerkit station validate` → `testerkit station check` | command | Y68 | |
| ← new `testerkit fixture setup <id>` | command | Y68 | |
| ← new `testerkit sequences list`, `profiles list`, `profiles show <name> --sequence <id>` | command | Y18, Y54 | `show` prints resolved values with origin |
| ← new `testerkit stations list` shows `ft_bench (base of bench_07, bench_08)` | command | Y56 | |
| `DiscoveryProtocol` ← new class attribute `kind` (`instrument`\|`fixture`) | plugin | Y70 | default `instrument` |
| `testerkit instrument list/show/cal`, `testerkit catalog datasheet` → ? | command | none | open, section 6 |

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
default_station: bench_01          # unchanged key; fate unspecified (section 6)
default_fixture: buck_3v3_bench
default_sequence: rail             # Y21, Y85
default_profile: development
mock_instruments: true             # stays (Y73)
phases:                            # Y26, Y44; guardband_pct/tur_min dropped (Y82)
  production:
    calibration: required          # warn | required, default warn
# dimensions: / units:             # Y24, Y25, Y72 — shape not specified (section 6)
```

- `default_sequence` added: runs with no test paths use it (Y21, Y29, Y85).
- `phases:` added; only `calibration` survives (Y44, Y82). Profiles cannot loosen it (Y44).
- `mock_instruments` stays here and a profile may also set it; order
  `--mock-instruments`/`--no-mock-instruments` → `TESTERKIT_MOCK_INSTRUMENTS` →
  profile → `testerkit.yaml` → off (Y73). The `pytest.ini` `addopts` route is not required.
- `required_inputs:` stays; its prompt entries use `prompt_type: text` instead of `input` (Y32, Y75).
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

- `id:` removed; the file name `buck_3v3` is the id (Y64). Run column `part_id` → `part_definition` (Y64).
- `part_number` + `revision` are the natural key; two files claiming one pair = load error (Y31, Y66).
- Class `Part` → `PartDefinition` (Y65, implied).
- `base:` stays and now follows the one merge rule (Y56, Y78; check today's merge first).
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
- `id:` removed; file name is the id. A project id that shadows a shipped definition = load error; vary a shipped one with a new id + `base:` (Y64).
- `range: {min, max}` → `{low, high}` (Y22, Y24).
- `revision:` optional (Y66). `driver:` optional default driver class (Y40). `base:` allowed on every definition kind (Y56).
- `type` is a category from `InstrumentType`; shipped `scope`, `fgen`, `eload` are rewritten to `oscilloscope`, `function_generator`, `electronic_load` (Y60 follow-up).
- `scaffold: true`: see section 6.
- A definition may state `resource_name` only as an overridable default; `serial_number`, `hostname`, `location`, `cal_*` live only in asset records (Y64).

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
- `id`, `protocol`, `driver`, `resource` removed: those belong to the bench role (Y38, Y65). `catalog_ref` → the `instrument:` key (Y59, Y65).
- `info.manufacturer`/`model`/`firmware` removed: they belong to the definition; stating them in an asset = load error (Y59).
- `info.serial` → `serial_number`; `calibration.{due_date,last_cal,certificate,lab}` → flat `cal_due`, `cal_last`, `cal_certificate`, `cal_lab` — the same names as run `instruments[]` (Y65).
- An asset states per-copy facts only and can change nothing else (Y59, Y64). `base:` is never used for a physical copy (Y63).
- Cross-file checks at load: definition exists; definition + serial unique; `instruments:` keys are roles of that definition; `resource_name` only on a fixture whose definition has `driver:` (Y65).
- Station asset: `hostname` is allowed on stations only; the run picks the station by `--station-serial` → `hostname` match → a single definition with no assets; ambiguity = error (Y62, Y64). Two files naming one hostname = load error (Y62).
- Asset records are optional (Y38); `init` writes none (Y85); `station setup` writes them (Y68).
- `serial_number` is free text: barcode, asset tag, PC name (Y64).
- Instrument asset `options` (mentioned in Y38) has no key in Y65: section 6.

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
- A station family shows in tools: `testerkit stations list` → `ft_bench (base of bench_07, bench_08)` (Y56). No `abstract` marker (Y56).
- Station says where, the instrument says who (Y38): roles are aliases role → `resource_name`; the identity that answers finds the asset.
- Identity mismatch stops the run in every phase (Y41); nothing declared is recorded `unchecked`.
- Two identical models with neither `resource_name` nor `serial_number` pinned = session-start error (Y38).
- Role binding: a test's role-named argument binds to the same-named station role (Y46).
- Per-bench facts are written by `testerkit station setup` (Y62, Y68); no machine-wide station file; only `machine_id` stays machine-wide (Y62).
- `supported_phases` (today a `StationConfig` field) has no row: section 6.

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
stations: [bench]                  # Y69 (a definition id covers every definition that builds on it)
connections:
  vin_source:
    name: vin_source               # repeated key; see section 6
    uut_pin: TP_VIN
    net: VIN_5V
    instrument_role: psu           # was `instrument:` (Y60)
    instrument_channel: CH1
    instrument_terminal: hi
  vout_measure:
    name: vout_measure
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
    name: vin_source
    uut_pin: TP_VIN
    net: VIN_5V
    instrument_role: hv_psu
    instrument_channel: CH1
    instrument_terminal: hi
  vout_measure: null               # removes the inherited entry (Y78)
  vout_hv:                         # new name adds
    name: vout_hv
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
# before
id: dual_site_bench
part_id: dual_rail_uut
station_types: [bench]
sites:
  - name: left
    connections:
      vout: {name: vout, instrument: dmm, instrument_channel: "1", instrument_terminal: hi, uut_pin: TP_VOUT, net: VOUT_3V3}
```
```yaml
# after
parts: [dual_rail_uut]
stations: [bench_dual]
sites:
  - name: left
    connections:
      vout: {name: vout, instrument_role: dmm, instrument_channel: "1", instrument_terminal: hi, uut_pin: TP_VOUT, net: VOUT_3V3}
```

(The real file writes each connection on separate lines; `sites:` is not
changed by any row. `stations: [bench_dual]` is the example's station definition id; the
example today wrote `station_types: [bench]` with a station file naming `station_type: bench`.)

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
    name: vout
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

- `id` removed (Y64). `part_id` → `parts: [..]`; `part_family`, `part_revision` removed; `station_types` → `stations` (Y69). `stations:` is left out above: Y69 defines the list but not what an omitted list means (today an empty `station_types` = any station, `models/test_config.py`); see section 6.
- Connection `instrument:` → `instrument_role:`; route `switch:` → `switch_role:` (Y60).
- `serialized: true` is opt-in per fixture; the scan never chooses the definition (Y45, Y67).
- Instruments a fixture needs are derived from its `connections:` roles plus its own `instruments:`; checked at load against the station; no list (Y69).
- One role namespace across station and fixture `instruments:`; a duplicate = load error. An instrument that stays on the bench across fixture swaps goes in the station; one that leaves with the fixture goes in the fixture (Y70).
- An active fixture reports model + serial; checked like an instrument, no prompt (Y61, Y66, Y67). A wiring-only fixture or a development run asks nothing (Y67).
- `manufacturer` + `model` (+ `revision`) are optional on fixture/station definitions; when set, new run columns `fixture_manufacturer`, `fixture_model` fill (Y66).
- Fixture selection, no profile needed: `--fixture` → profile `fixture:` → `default_fixture` → none if no step needs one → ask among fits (Y67). Fixture `uut_resource` has no row: section 6.
- `testerkit fixture setup <id>` writes the active-fixture file; passive wiring is typed by hand or by an AI agent (Y68). Discovery plugins gain `kind = "fixture"` (Y70).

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
steps:
  - name: within_spec
    test: tests/test_rail.py::test_rail_within_spec
    characteristics: [rail_3v3]
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
  - name: holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    characteristics: [rail_3v3]
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
  - name: idle_current
    test: tests/test_rail.py::TestIdle::test_idle_current
    characteristics: [rail_3v3, idle_current]
    limits:
      i_idle: {characteristic: idle_current, tolerance_pct: 20}
  - name: no_load_voltage
    test: tests/test_rail.py::TestIdle::test_no_load_voltage
    characteristics: [rail_3v3, idle_current]
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
```

And the 04 sidecar's replacement (limits restated per step; see section 6 on
sequence-level defaults):

```yaml
steps:
  - name: within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}
  - name: holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}
  - name: intermittent_glitch
    test: tests/test_rail.py::test_intermittent_glitch
    retry: {max_retries: 2, delay: 0.05}
```

- File `sequences/<id>.yaml`; run with `pytest --sequence rail`, or bare `pytest` with `default_sequence: rail` (Y14, Y21).
- A step is one of `test:` / `sequence:` / `prompt:`; `test:` is a pytest node id (Y12, Y75). Step `name:` is unique in the sequence (Y76, amends Y51's `id`).
- A step carries today's marker fields unchanged — `limits`, `sweeps`, `mocks`, `retry`, `prompts`, `characteristics`, `connections` — plus `params`, `requires`, `on_fail`, `roles` (Y13, Y46, Y49).
- The test file is untouched; markers in code stay as defaults. Cascade, later wins: code default < sequence default < calling step < step < profile < command line (Y15, Y21, Y79).
- A class is a code-defined sequence; a YAML step calling a whole class is deferred, so methods are listed as steps (Y13, Y86). Bare pytest shows the class as a group row (Y76).
- Same test twice in a sequence = two steps with their own config (S2, Y14).
- Limits: `characteristic_id` → `characteristic` (Y77); `{min, max}` → `{low, high}` (Y22).
- Part files are never patched by sequences or profiles (Y15, Y79).
- Bare pytest prints one friendly line: `Running without a sequence. Available: rail — use pytest --sequence <name>` (Y30).
- Bare runs count toward Latest with empty `sequence_id`; the Latest key is `(uut_part_number, uut_serial_number, test_phase, sequence_id)` (Y29, Y83).

### 3.8 Sequence patterns

Before for all of these: no equivalent (the deleted `TestSequenceConfig` is not
in the tree). The closest today is a sidecar entry (3.7) or a profile `tests:` entry (3.9).

**Params, sweeps, generators, `{param:}`.**

Before (`docs/how-to/execution/vector-expansion.md`, YAML sweep generators today):

```yaml
sweeps:
  - {vin: {linspace: [3.3, 5.5, 11]}}
  - {load: {arange: [0.0, 1.0, 0.1]}}
```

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

- Generators: `linear(start, stop, step= | count=)`, `logarithmic(start, stop, count=)`, `repeat(value, count)`; arguments always named; identical in Python and YAML (Y11). `{linspace: [a, b, n]}` → `{linear: {start: a, stop: b, count: n}}`; `{arange: [a, b, s]}` → `{linear: {start: a, stop: b, step: s}}` (both ends now included; a step that does not land on `stop` is a load error).
- Same layer keys step together (equal lengths); separate layers multiply, outer to inner (Y6). `sweeps` = the loop definition; vectors = the expanded rows (Y3).
- `{param: name}` is allowed in `params:`, `sweeps:` values, list elements, a whole list, and generator arguments; resolved before generators expand; type-checked; never inside limits (Y21, Y55).
- A test argument gets a value only from its own step: a constant or `{param:}`. No by-name flow between steps (Y21).
- A sequence's top-level `params:` is its interface; callers and profiles may set only declared names (Y54, Y74). `testerkit sequences list` shows `line_reg(vmin=3.0, vmax=6.0)` (Y54).
- A vector-count preview is shown before running (config-design §3.5 example: `vin(3) × load(2) = 6 vectors, outer: vin`); the equal-length check runs after references and generators resolve (Y21, Y55).
- `on_fail: continue` is the default; `stop` = pytest `-x` semantics (Y20).
- Who walks the vectors follows the test signature (Y47, existing behaviour).

**Sub-sequence call.**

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

- Data shows a group row for the call with the inner steps under it (section 4). Profiles address inner steps by path `temp_points/rail` (Y21, Y76).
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
    prompt:
      message: "Chamber reading"
      prompt_type: number
      unit: degC
      limit: {low: 24, high: 26}                       # unit defaults to the prompt's
  - name: rail
    test: tests/test_rail_temp.py::test_rail_at_temp
    requires: [lid]
    params: {temp: {output: chamber_actual}}           # implies requires: [chamber_actual] (Y75)
    prompts:                                           # the test asks via prompt("polarity")
      polarity: {message: "Which polarity?", prompt_type: choice, choices: ["pos", "neg"]}
      note: {message: "Operator note", prompt_type: text}
```

- Step type is exactly one of `test:` | `sequence:` | `prompt:`; run column `step_type` (Y75).
- One dialog shape (`PromptConfig`): `message`, `prompt_type` = `confirm` | `choice` | `text` | `number` (`input` → `text`), `choices`, `unit`, `timeout_seconds`, `limit` (Y75).
- Plural = map keyed by name (`limits`, `prompts`, `params`, `sweeps`); singular = one value (`prompt`, `test`, `sequence`, `limit`) (Y75).
- `gate:` and `expect:` are retired; plural `limits:` on a prompt step is retired; "declined → TERMINATED" is retired: a wrong answer is FAILED, operator Stop/cancel/timeout is TERMINATED with cleanup (Y75).
- No limit → DONE; meets → PASSED; misses → FAILED with the default `on_fail: continue`; protection is `requires:` (Y75).
- A prompt step accepts only `name`, `prompt`, `params`, `sweeps`, `requires`, `on_fail`; anything else = load error (Y75, Y76).
- Recorded: every answer as a typed output; a judged number also as a measurement named by the step name (or the `prompts:` key). Text answers are not measurements (Y75).
- A `limit:` in a `prompts:` entry plus the same name in the test's `limits:` = load error (Y75).
- A prompt step with its own `sweeps:` cannot be an `{output:}` source; use a looped sub-sequence (Y75).
- Message placeholders are bare `{name}` from the step's own params only; unknown = load error (Y75).
- CI: auto-confirm presses Continue only; `choice`/`text`/`number` need `auto_answer:` (usually in a CI profile by step name); any run with an automatic answer is stamped `development` (Y75).

**Step role re-point.**

```yaml
- name: rail_b
  test: tests/test_rail.py::test_rail_within_spec
  roles: {dmm: dmm2}               # the test's `dmm` is the station's `dmm2` (Y46)
```

Checked at load: the target role exists on the station and the test uses that
name. Both role fixtures and `instrument("…")` honour it (Y46).

**`requires`.**

```yaml
- name: hipot
  test: tests/test_hv.py::test_hipot
  requires: [lid]                  # selecting `hipot` also runs `lid` (Y8, Y19)
```

A failed requirement → this step SKIPPED with the reason; a later step, a cycle,
or a profile-skipped required step = load error (Y19).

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

**After** (`rail_family` disappears: its sweep now lives in `sequences/rail.yaml`, 3.7)

```yaml
# profiles/development.yaml
sequences: [rail]                  # Y16, Y18
test_phase: development            # Y35
steps:                             # container shape: section 6
  within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
  holds_across_input:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
```
```yaml
# profiles/production.yaml
sequences: [rail]
test_phase: production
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
sequences: [rail]
test_phase: characterization
steps:
  within_spec:
    limits: {v_rail: null}         # Y79: removed -> recorded, not judged (DONE)
  holds_across_input:
    sweeps:
      - {vin: [3.0, 3.3, 3.6, 4.0, 4.5, 5.0, 5.5, 6.0]}   # lists replace whole
    limits: {v_rail: null}
```
```yaml
# profiles/ci.yaml   (illustrative)
sequences: [buck]
test_phase: development
mock_instruments: true             # Y73
params: {vin: 5.0}                 # sets a declared sequence param for every sequence in scope (Y74)
steps:
  lid_state:
    prompt: {auto_answer: "closed"}   # Y75; where `auto_answer` sits: section 6
```

- `facets:` removed; `test_phase:` is the typed key, recorded on every run (Y17, Y35).
- `extends:` removed; a delta shared by two profiles but not in the sequence is repeated (Y7).
- `sequences: [...]` names the scope. With `steps:` it is required and every step name must exist in each listed sequence; without it only non-step fields (`test_phase`, `fixture`, default `on_fail`) (Y18).
- A profile may change any step field, `skip: true` (SKIPPED with reason), override `on_fail`, set `test_phase`/`fixture`. It may not add or reorder steps, skip a required step (error), or use `markexpr`/`keyword` (Y18).
- Override grain: a keyed map (`limits`, `params`, `prompts`) merges by key; a named entry replaces whole (cannot change only `high`); unnamed entries untouched; `name: null` removes (Y79). Hence the sequence supplies a default limit for the profile to replace (every target must exist, Y18).
- Phase of a run: profile `test_phase` → `--test-phase`/`TESTERKIT_TEST_PHASE` → `development`; a profile plus a different flag = error (Y18 C6, Y35). Demotion to `development` (dirty git, mocks) stays; no reason field is recorded (Y50).
- Selection: `--sequence <id>` + `--test-profile <name>` (or `default_profile`) (Y17).
- Station design key (`station_type:`), `verify_requires_limit`, `runner:`: section 6.
- `testerkit profiles list [--test-phase] [--sequence]` and `profiles show <name> --sequence <id>` print resolved values with their origin (Y18 C5).
- A profile cannot loosen the `phases:` calibration gate (Y44). Phase-level guardband was dropped; guardband lives on the limit as `guardband_pct` (Y82).

### 3.10 What `testerkit init` writes

Today (`src/testerkit/init.py`, `src/testerkit/cli/project.py`):

| Tier | Writes today |
|---|---|
| `bringup` | dirs `tests/`, `reports/`; `pyproject.toml`; `tests/conftest.py` (MagicMock `dmm`/`psu`); `testerkit.yaml` (`name:` only); `.gitignore`, `README.md`, `.vscode/`; `tests/test_smoke.py` + sidecar `tests/test_smoke.yaml` |
| `bench` | bringup's base plus dirs `parts/ stations/ fixtures/ instruments/`; `stations/starter_station.yaml`; `parts/example_part.yaml`; `fixtures/example_fixture.yaml`; per-role asset files `instruments/psu.yaml`, `instruments/dmm.yaml`; `tests/test_example.py` (inline `testerkit_sweeps` + `testerkit_limits` markers); `testerkit.yaml` with `data_dir`, `default_station`, `default_fixture`, `mock_instruments: true`; `pyproject.toml` `addopts = "-v --station=starter_station --mock-instruments --uut-serial=STARTER001"` |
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
# default_station: ...             # not listed by Y85; section 6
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
  vout_measure:
    name: vout_measure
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
# parts/example_part.yaml            # as today minus `id:` (Y64)
name: Example Part
pins: {TP_VOUT: {name: TP1, net: VOUT_3V3}}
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
  production: {calibration: required}   # Y44, Y85
```

- `stations/starter_station.yaml` (`id: starter_station`) → `stations/starter.yaml` (no `id:`) (Y64, Y85). Role entries carry `type`, `definition` (→ shipped definitions), `mock: true`; `mock_config` is unchanged (Y73) and omitted above for brevity.
- Placeholder resource names such as `TCPIP::192.168.1.100::INSTR` would be `resource_name:` if kept (Y57); Y85 does not say whether the starter keeps them.
- `fixtures/example_fixture.yaml`: `part_id` → `parts:` (Y69); `instrument:` → `instrument_role:` (Y60); the fixture lists no `stations:` (Y69 / section 6).
- Whether the bench step restates the markers' `sweeps`/`limits`, and where `--station=starter_station --uut-serial=STARTER001` in `addopts` go: section 6.
- Today the `bringup` tier writes `tests/test_smoke.py` + `test_smoke.yaml`; Y85 names `tests/test_example.py` with inline markers and no sidecar.

---

## 4. Results: before and after

Only renamed, added or removed columns are shown. Before = `RUN_ROW_SCHEMA`,
`_MEASUREMENT_STRUCT`, `_INSTRUMENT_STRUCT` in `src/testerkit/data/schemas.py`.
Values are illustrative. No read adapter; the schema stamp moves to the next
pre-1.0 epoch and old data is not kept (Y52). Vector columns and the IO struct
are unchanged by any row.

### 4.1 Run row (`record_type = run`)

Run on the second bench (asset `bench_02`, 3.5), production profile, sequence `buck`.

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
sequence_id: buck                   # Y36; empty on a bare run
profile_id: production              # Y36; empty on a bare run
test_phase: production              # kept (Y35)
# new, filled only when set on the definition (Y66):
# station_manufacturer, station_model, fixture_manufacturer, fixture_model
# removed: part_id, station_id, station_type, fixture_id
```

- Kept: `uut_part_number`, `uut_revision`, `uut_serial_number`, `uut_lot_number`, `part_name`, `part_revision`, `station_name`, `machine_id`, `operator_id`, `operator_name` (Y64, Y66, Y80).
- Latest key: `(uut_part_number, uut_serial_number, test_phase, sequence_id)` (Y83).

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
step_target: "Close the lid, then continue"   # the value of `prompt:` (a mapping form: section 6)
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
protocol: visa                       # not mentioned by any row (section 6)
manufacturer: Generic                # instance fields bare (Y52)
model: PSU
serial_number: SIM-PSU-001
firmware: "1.2"
cal_due: "2027-01-01"
cal_last: "2026-01-01"
cal_certificate: CAL-PSU-2026-001
cal_lab: In-house
identity_source: instrument          # new: instrument | config | none (Y43)
cal_source: config                   # new: instrument | config | none (Y43)
mocked: false
```

- Both events stay in the append-only log: run start = declared (definition → role → asset); connect = live identity + asset by live serial. The run row's entry takes each field's latest non-empty value (Y42).
- `identity_source: config` = a pin existed but nothing reported; `none` = no report and no pin (Y61). `cal_source: instrument` only when the driver has the optional attribute `cal_due` (Y84); a conflict with the asset record stops the run under the cal gate (Y44).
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
instrument_id: generic_dmm           # note: a catalog id here, a role name in the run entry today
resource: TCPIP::192.168.1.102::INSTR
serial: MY53001234
# after
role: dmm
definition: generic_dmm              # Y52 ("same renames on the event"), Y60 (implied name)
resource_name: TCPIP::192.168.1.102::INSTR   # Y57
serial_number: MY53001234            # Y52 bare instance field; N2 still lists `serial` as open (section 6)
```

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
| facet | removed; `--sequence` + `--test-profile`, typed `test_phase:` | Y17, Y35 |
| profile `extends` | removed; shared part moves to the sequence step | Y7 |
| `address` / bare `resource` | `resource_name`: the string a driver uses to reach a device | Y57 |
| params / inputs / conditions | `params` = what a step gives a test (config); `inputs` = what the run records; `conditions` = spec side only (band `when:`) | Y53 |
| `sweeps` / vectors | `sweeps` = the loop definition; vectors = the expanded rows (not "points") | Y3 |
| `id` of a step | step `name` | Y76 |
| phase | `test_phase` everywhere (never bare `phase`) | Y35 |
| guardband (phase level) | dropped; guardband lives on a limit | Y82 |
| machine-local station settings | project files written by `station setup`; only `machine_id` stays machine-wide; `.testerkit/` is tool state | Y33, Y62 |
| `lookup` / `steps` limits | bands (covered subsets) | Y81 |
| "calibration" in a unit record | asset `cal_*` fields, optionally reported by the driver (`cal_due` attribute), gated by `phases.<phase>.calibration` | Y44, Y65, Y84 |
| UUT / unit / part | UUT = the role; unit = the physical thing (never a file); part = the definition; `uut_*` columns stay | Y64, Y66, Y80 |
| equipment vs product natural keys | equipment = manufacturer + model (+ revision); product = part_number + revision | Y66 |

---

## 6. Open items

Where the log is silent, ambiguous, or two rows disagree. Nothing below was
decided by this document; the examples above either omit the item or keep
today's key and say so.

1. **Profile `steps:` container shape.** Y18/Y51/Y76 say profiles override "by step name or path" and Y75(4) says plural keys are maps keyed by name, while a sequence's `steps:` is a list. The after-profiles use a map keyed by step path; no row states it.
2. **Profile keys with no row.** `station_type:` (Y16/Y18 say the profile sets the station design; Y56 renames it `station_family:`; Y64 retires the `station_type`/`station_family` run column only), `verify_requires_limit` (Y79 gives `limits: {name: null}` for record-only; no row retires the key), and the profile `runner:` block (`addopts`, `markers`; Y18 forbids only `markexpr`/`keyword`). Also the per-step `runner:` of today's sidecar entries (`markers` such as `flaky`).
3. **Sequence-level defaults.** Y13 maps class-level markers to "sequence-level fields", but only `sweeps` (Y12) and `params` (Y21/Y54) are specified at sequence top level. A file-wide `limits:`/`retry:` (as in the 04 sidecar) has no home, so the example repeats it per step.
4. **`default_station` and the starter's `addopts`.** Y62/Y64 give the station lookup order (`--station-serial` → `hostname` → single definition with no assets) without `default_station`; Y85's `bench` list omits it; the starter's `pyproject.toml` has `--station=starter_station` and `--uut-serial=STARTER001` today. Also unmentioned: `--no-test-profile`, `--strict-traceability`.
5. **`testerkit.yaml` shapes.** `dimensions:` and `units:` (Y24/Y25/Y72) have no key shape (names, synonyms, quantity). `phases:` is specified only for `calibration`; the serial/traceability prompting policy that Y32/Y61/Y67 call "phase policy" has no key.
6. **Fixture details.** `uut_resource` (and per-site) after Y57; the connection's repeated `name:` (today required; config-design O19 still lists "key + `name:` typed twice"); what an omitted `parts:`/`stations:` list means (today an empty `station_types` = any station).
7. **Station/definition fields with no row.** Station `supported_phases`; role `channels`/`description`; instrument definition `scaffold:` (Y68 writes definitions "no `scaffold:` flag" while shipped ones carry `scaffold: true`); asset `options` (Y38 lists it, Y65's field list omits it).
8. **Run `instruments[]` and events.** `protocol` and `driver` are not mentioned (Y52/Y60); Y42's "entry state `declared` → `observed`" has no named field; event `serial` vs `serial_number` is still N2 (open in config-design) while Y52 says "same renames on `InstrumentConnected`"; renames for `InstrumentDisconnected`/`CalibrationWarning` `instrument_id`, `RunStarted` (`part_id`, `station_id`, `station_type`, `fixture_id`), and the step events' code-identity fields (`node_id`, `file`, `module`, `class_name`, `function`) vs Y76's dropped columns and new `step_type`/`step_target`.
9. **`step_target` for a prompt step** whose `prompt:` is a mapping rather than a one-line string: Y76 says "the value of the step's key" — a message string, the mapping, or something else? (Y80 also notes a clash with `mocks:` `target:`.)
10. **Y66 "values copied from the file and marked as copied"** for `uut_*` when the unit says nothing: the mark's name/column is not specified.
11. **Part identity fallback.** Y31 says a part's number is `part_number:` "else its `id`"; Y64 removes `id:` (file name is the id). Presumably the file name; not stated.
12. **CLI/MCP renames with no row.** `testerkit instrument list/show/cal`, `testerkit catalog datasheet`, MCP `testerkit_project` kinds `catalog`/`instrument_asset` (the full-picture proposal renamed them; no Y row adopted that). Env var names for `--fixture-serial` and `--station-serial`. Y18 C5 writes `[--phase]`; Y35 says `test_phase` everywhere; this document uses `--test-phase`.
13. **Class names beyond Y65.** `StationInstrumentConfig`, `InstrumentInfo`, `CalibrationInfo`, `ProfileConfig`, `TestEntry`, `SidecarConfig` (sidecars retire, Y15), `Limit`; `Part` → `PartDefinition` is implied by Y65's list. Also the shipped package folder `src/testerkit/catalog/generic/` (Y59 names the project folder only).
14. **`auto_answer:` placement** (Y75: "usually set by a CI profile by step id"): inside the prompt override? The shape of a profile override of a prompt step's fields is not stated.
15. **`testerkit init` details.** Whether `sequences/example.yaml` restates the example test's markers (`sweeps`, `limits`) or leaves them in code; whether the starter station keeps `resource_name` values and `mock_config`; the exact contents of `profiles/production.yaml` and `characterization.yaml`; Y85 names `tests/test_example.py` for `bringup` while today `bringup` writes `tests/test_smoke.py`.
16. **Canonical `type:` names.** Y60 says to rewrite shipped `scope`/`fgen`/`eload` to canonical names without listing them; this document used the `InstrumentType` enum values (`oscilloscope`, `function_generator`, `electronic_load`).
17. **Illustrative test arguments.** `tests/test_rail_temp.py::test_rail_at_temp(temp)` and the Testblox driver/card names are placeholders; no repo file has them.

Not open, but stale: `config-design.md` still shows `gate:` (§3.2/§3.6), role keys `instrument_id:`/`serial:` (§6d), `station_type:` on profiles (§4, §6), `mock_instruments` leaving `testerkit.yaml` (§6), and `guardband_pct`/`tur_min` in `phases:` (§6). The log wins: Y75, Y60, Y64, Y73, Y82.
