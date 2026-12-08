# Instrument definition schema reference

Authoritative shape of an instrument definition file in the project's `instruments/` folder — fields, validation rules, and a decision tree for where each datasheet spec lands.

For worked recipes (one per recurring datasheet shape), see the [instrument definition cookbook](cookbook.md).

**Status:** Frozen at `CATALOG_SCHEMA_VERSION = "1.0"` for the 0.1.0 release. Schema evolution within `1.0` is additive only — new optional fields and new enum values are allowed; renames, removals, and type narrowing require a version bump.

For the full Pydantic model surface backing every field below, see [models reference](../data/models.md#instrumentdefinition).

## File shape

An instrument definition is a single YAML document in the project's `instruments/` folder (any subfolder, except folders holding Python code). Every field below sits at the root of the document. **There is no wrapper key** — the file *is* the definition. The file name is the definition's id (`generic_psu.yaml` is `generic_psu`); an `id:` line is a load error. A key `scaffold:` is also a load error: delete it, and add `datasheet:` when the definition was checked against a datasheet.

```yaml
# instruments/generic_psu.yaml
manufacturer: Generic
model: "PSU"
name: "Generic DC Power Supply"
description: "Programmable DC power supply for sourcing voltage and current to UUT"
type: psu                      # an InstrumentType name: dmm | psu | oscilloscope | function_generator | smu | electronic_load | …
datasheet: datasheets/e36312a.pdf  # optional — path or URL; set when checked against the datasheet
revision: "A"                  # optional — datasheet / hardware revision described
interfaces: [usb, lan, gpib]   # optional — supported control interfaces
form_factor: bench             # optional — bench | pxi | modular | …
driver: pymeasure.instruments.keysight.KeysightE36312A  # optional default driver
base: null                     # optional — variant inheritance (see Variants below)
channels:                      # dict[name, ChannelTopology]
  "CH1":
    terminals: [hi, lo]
    connector: binding_post
    ground: floating
attributes:                    # dict[name, Attribute] — board-level facts
  weight: {value: 157}
capabilities:                  # list[InstrumentCapability]
  - function: dc_voltage
    direction: output
    channels: ["CH1"]
    signals:
      voltage:
        range: {low: 0, high: 30, unit: V}
```

Field reference — `InstrumentDefinition`:

| Field | Type | Required | Notes |
|---|---|---|---|
| `manufacturer` | `str` | yes | |
| `model` | `str` | yes | |
| `name` | `str \| None` | no | Defaults to `"{manufacturer} {model}"` |
| `description` | `str \| None` | no | |
| `type` | `str` | yes | Advisory `InstrumentType` name: `dmm`, `oscilloscope`, `function_generator`, `psu`, `electronic_load`, `smu`, … A synonym (`scope`, `fgen`, `eload`, `power_supply`, …) loads with a warning and is stored as the canonical name. A custom name loads lowercased and stripped, otherwise as written. |
| `base` | `str \| None` | no | Id of the instrument definition to inherit from; resolves only to a definition file inside the project's `instruments/` folder (see Variants) |
| `datasheet` | `str \| None` | no | Path or URL of the manufacturer's datasheet; set when the definition was checked against it |
| `revision` | `str \| None` | no | The datasheet / hardware revision the definition describes |
| `driver` | `str \| None` | no | Dotted path used as default when a station omits `driver:` |
| `interfaces` | `list[str]` | no | |
| `form_factor` | `str \| None` | no | |
| `channels` | `dict[str, ChannelTopology]` | no | List every channel that the capabilities below reference. Not enforced at load time — typos resolve to an empty channel and quietly fail at runtime. |
| `attributes` | `dict[str, Attribute]` | no | Board-level facts that don't belong to a single capability |
| `capabilities` | `list[InstrumentCapability]` | no | The measurement and source functions this model can do |

Unknown root-level keys are rejected at load time.

## Decision tree — where does this datasheet spec go?

| Datasheet spec | Schema location |
|---|---|
| Voltage / current / power range | `capabilities[].signals.X.range` |
| Accuracy (±% rdg + % range + offset) | `capabilities[].signals.X.accuracy` |
| Accuracy that varies by frequency / range / mode | `capabilities[].signals.X.bands[]` (`SpecBand`) |
| Display digits, ADC bits, resolution value | `capabilities[].signals.X.resolution` |
| Frequency / temperature / humidity envelope | `capabilities[].conditions.X.range` |
| Coupling, impedance, NPLC, filter, sense mode | `capabilities[].controls.X` |
| Sample rate, memory depth, input noise | `capabilities[].attributes.X` (per capability) |
| Weight, warmup time, calibration interval, max altitude | `attributes.X` at the root (board-level) |
| Connector type, terminal layout | `channels.X` ([ChannelTopology](#channel-topology)) |
| Option codes / SKU variants | Separate definition file with `base:` referencing the parent (see [Variants](#variants-option-codes)) |
| `function:` value (`dc_voltage`, `waveform`, …) | [MeasurementFunction enum](#measurementfunction-enum) |

## Capabilities

Every entry in `capabilities[]` is an `InstrumentCapability` — a measurement or stimulus function with typed parameter dicts.

```yaml
# instruments/keysight_34461a.yaml (under capabilities:)
capabilities:
  - function: dc_voltage         # MeasurementFunction enum — see below
    direction: input             # input | output | bidir | transform
    channels: ["1", "2"]         # explicit list or range syntax "ai[0:7]"
    readback: false              # optional — true marks a built-in meter rather than the primary measurement
    unit: V                      # optional fallback when every signal shares units
    signals:                     # what's being measured / sourced
      voltage: {range: {low: 0.1, high: 1000, unit: V}}
    conditions:                  # what affects the spec but the user doesn't dial
      frequency: {range: {low: 3, high: 300, unit: Hz}}
    controls:                    # user-adjustable knobs
      range: {options: [0.1, 1, 10, 100, 1000]}
    attributes:                  # fixed hardware facts for this capability
      settling_time: {value: 0.5, unit: s}
    bands:                       # capability-wide conditional overrides
      - when: {frequency: {low: 3, high: 5, unit: Hz}}
        accuracy: {pct_reading: 0.35}
```

The four parameter dicts (`signals`, `conditions`, `controls`, `attributes`) are mutually exclusive: a single name may not appear in `signals` and `conditions`, `signals` and `controls`, or `conditions` and `controls`. (Names in `attributes` are not cross-checked against the other three — `attributes` describes inherent facts, while the other three describe operating parameters.)

The capability-level `unit:` field is informational. Consumers fall back to it only when the signal's own unit isn't set; the model itself accepts whatever you write.

### signals — measured or sourced dimensions

Each `Signal` carries a `range`, optional `accuracy` and `resolution`, and optional `bands` for condition-dependent overrides.

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
signals:
  voltage:
    range:      {low: -10, high: 10, unit: V}
    accuracy:   {pct_reading: 0.05, pct_range: 0.01, absolute: 0.001}
    resolution: {digits: 6.5}                  # OR {bits: 16} OR {value: 0.001, unit: V}
    bands:                                     # apply only when the when-clause matches
      - when:     {frequency: {low: 3, high: 5, comparator: GELT, unit: Hz}}
        accuracy: {pct_reading: 0.35, pct_range: 0.03}
      - when:     {frequency: {low: 5, high: 300, unit: Hz}}
        accuracy: {pct_reading: 0.01, pct_range: 0.005}
```

| Field | Type |
|---|---|
| `range` | `RangeSpec` |
| `accuracy` | `AccuracySpec` |
| `resolution` | `ResolutionSpec` |
| `value` | `float` (part-side scalar — instruments use `range`) |
| `unit` | `str` |
| `bands` | `list[SpecBand]` |
| `qualifier` | `SpecQualifier` |

**`AccuracySpec`** — `pct_reading`, `pct_range`, `absolute`, `unit` (optional; only when the absolute term's unit differs from the signal's, e.g. dB on a percent-range signal).

**`ResolutionSpec`** — `bits`, `digits`, `value`, `unit`. Pick one of `bits` / `digits` / `value` to describe how the instrument quantizes — combining them isn't validated but isn't meaningful either.

### conditions — operating conditions that affect accuracy

Continuous (`range`) or discrete (`options`), with optional `bands` for nested overrides. Conditions are *not* user-set per measurement — they describe the operating envelope under which signals were characterized.

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
conditions:
  frequency:
    range: {low: 3, high: 300000, unit: Hz}
  temperature:
    range: {low: 18, high: 28, unit: degC}
  calibration_interval:
    options: ["24_hour", "90_day", "1_year", "2_year"]
```

### controls — user-configurable knobs

Discrete `options` or continuous `range`. Can carry `default`, `resolution` (step size), and `bands`. Reference these from `SpecBand` `when:` clauses.

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
controls:
  coupling:
    options: ["AC", "DC", "GND"]
    default: "DC"
  v_per_div:
    range:      {low: 0.001, high: 10, unit: V}
    resolution: {value: 0.001, unit: V}
  power:
    range: {low: -20, high: 20, unit: dBm}
    bands:
      - when:  {frequency: {low: 250000, high: 3200000000}}
        range: {low: -20, high: 25, unit: dBm}
```

### attributes (per-capability) — fixed hardware facts

Capability-scoped facts that don't change with operating point — bandwidth, sample rate, input noise. May carry `bands` for facts that *do* vary with condition (e.g. test current that depends on resistance range).

```yaml
# instruments/keysight_34461a.yaml (under attributes:)
attributes:
  sample_rate:
    value: 5000000000
    unit: Sa/s
  scpi_version:
    value: "1997.0"
  test_current:
    value: 0.001
    unit: A
    bands:
      - when:  {range: 100}
        value: 0.001
      - when:  {range: 10000}
        value: 0.0001
```

Each `Attribute` must carry exactly one of `value` (numeric, string, or bool), `range` (low/high), or `options` (enumerated list) — *or* it may carry only `bands` when every value is condition-dependent. Combining more than one of `value` / `range` / `options` raises a validation error at load time.

### Board-level `attributes:` (file root)

Device-wide facts that don't belong to any single capability live at the root, *not* nested under a capability:

```yaml
# instruments/keysight_34461a.yaml (under attributes:)
attributes:
  operating_temperature: {range: {low: 0, high: 55, unit: degC}}
  storage_temperature:   {range: {low: -40, high: 71, unit: degC}}
  weight:                {value: 157}
  warmup_time:           {value: 900, unit: s}
  calibration_interval:  {value: 730, unit: d}
  max_working_voltage:   {value: 11, unit: V}
  pollution_degree:      {value: 2}
  max_altitude:          {value: 2000, unit: m}
```

Conventional names (not enforced, but consistent across vendors): `operating_temperature`, `storage_temperature`, `operating_humidity`, `storage_humidity` (use `range`); `weight`, `dimension_*`, `warmup_time`, `calibration_interval`, `pollution_degree`, `max_altitude`, `power_*`, `usb_bus_speed`, `max_working_voltage`.

## `SpecBand` — condition-dependent overrides

A `SpecBand` says "at this operating point, here are the specs." Any field set on the band overrides the parent default; any field left `None` inherits.

Each snippet below is a separate `bands:` list (one list per signal, control or attribute); the shapes are not meant to share a list.

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
bands:
  - when:
      rate: "SLOW"                              # string match
      frequency: {low: 20, high: 300}            # range match (units inherited from sibling)
    accuracy: {pct_reading: 0.10}
```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
bands:
  - when:
      output_impedance: 50                      # scalar float match
    range: {low: 0, high: 2, unit: V}
```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
bands:
  - when:
      output_impedance: [50, 600]               # list membership
    accuracy: {pct_reading: 0.3}
```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
bands:
  - when:
      frequency: {value: 100000000, unit: Hz}   # point with explicit unit
    accuracy: {pct_reading: 0.05}
```

**`when:` keys** name a `signals`, `conditions` or `controls` entry on the *same capability*. The loader does not reject an unknown key: a key that is close to, but not exactly, a name the project declares under `dimensions:` in `testerkit.yaml` loads with a warning, and any other key loads as written (see [Names and units](../configuration.md#names-and-units)). A misspelled key therefore never matches an operating point. Bands that overlap must be nested, and the innermost holds; rows that meet at an edge end the first with `comparator: GELT`.

**`when:` values** — pick by what you need to express:

| YAML shape | Match logic |
|---|---|
| `{low: 20, high: 300}` | `RangeSpec` — `low <= val <= high` (comparator default `GELE`) |
| `{value: 100e6, unit: Hz}` | `PointSpec` — exact equality with explicit unit |
| `{values: [50, 600], unit: ohm}` | `ListSpec` — membership with explicit unit |
| `"SLOW"` | bare string — exact equality |
| `50` | bare scalar — exact equality |
| `true` | bare bool — exact equality |
| `[50, 600, "HiZ"]` | bare list — membership |

When a `RangeSpec` / `PointSpec` / `ListSpec` `when:` value omits `unit:`, the validator copies it from the sibling whose `range.unit` the key references. Bare scalars and lists carry no unit — only use them when the sibling unit is unambiguous.

Multiple `when:` keys are ANDed (every clause must match). An empty `when: {}` is unconditional and always applies.

## `qualifier` — calibration confidence

`Signal`, `Attribute`, and `SpecBand` carry an optional `qualifier:` indicating how trusted the value is. There is no implied default — omit it when unknown; setting it carries the meaning below.

| Value | Meaning |
|---|---|
| `guaranteed` | Warranted specification, tested and traceable |
| `typical` | Measured across representative units, not warranted |
| `nominal` | Design target, not individually tested |
| `supplemental` | Informational, not warranted |


```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
signals:
  voltage:
    range:     {low: -10, high: 10, unit: V}
    qualifier: guaranteed
    bands:
      - when:      {frequency: {low: 3, high: 5, unit: Hz}}
        accuracy:  {pct_reading: 0.35}
        qualifier: typical
```

## `MeasurementFunction` enum

Pick the **most specific** value the datasheet supports. See [`MeasurementFunction` in the models reference](../data/models.md#measurementfunction) for the full set (50+ values across DC, AC, RF, optical, environmental, motion).

Common mistakes:

| Wrong | Right | Why |
|---|---|---|
| `dc_voltage` for heater output | `heater_power` | Dedicated enum exists |
| `dc_current` for sensor excitation | `excitation_current` | Dedicated enum exists |
| `dc_voltage` for trigger I/O | `trigger` | Dedicated enum exists |
| Only `waveform` on a scope | Plus `dc_voltage`, `ac_voltage`, `frequency`, `rise_time`, `fall_time`, `pulse_width`, `duty_cycle`, `phase` | Scopes measure all of these |
| `dc_voltage` for 10 MHz ref | `reference_clock` | Dedicated enum exists |

## Channel topology

Declare every channel referenced from `capabilities[].channels` in the file-root `channels:` dict. The loader does not check this; a reference with no entry loads and has no topology.

```yaml
# instruments/keysight_34461a.yaml (under channels:)
channels:
  "ch1":
    label: "Channel 1"                   # optional display name
    terminals: [hi, lo, sense_hi, sense_lo]
    connector: bnc                       # ConnectorType enum
    connector_pin:                       # optional — terminal-role → pin number / name
      hi: 1
      lo: 2
    ground: shared                       # GroundTopology: floating, shared, earth
    optional: false                      # true = not present on all configurations
```

Allowed enum values (see [enums in the models reference](../data/models.md#terminalrole) for the full lists):

- **terminals** — `hi`, `lo`, `sense_hi`, `sense_lo`, `guard`, `ground`, `signal`, `trigger`, plus the four-wire impedance roles `hcur`, `hpot`, `lcur`, `lpot`.
- **connector** — physical connector at the chassis: `binding_post`, `banana`, `bnc`, `sma`, `smb`, `triax`, `terminal_block`, `screw_terminal`, `dsub`, `d_sub_9`, `d_sub_15`, `vhdci`, `phoenix`, `tekvpi`, `pxi`, `spring`, `probe`, `apc_3.5`, `type_n`, `k_2.4mm`, `v_1.85mm`, `proprietary`. (Bus / control interfaces — `usb`, `lan`, `gpib` — belong in the file-root `interfaces:` field, NOT in `connector:`.)
- **ground** — `floating`, `shared`, `earth`.

## Variants (option codes)

Hardware option codes ("Opt. 521", "Option S20") that change SKU and behavior live in their **own definition file** that points back at the base with `base:`. The loader merges the variant on top of the base at load time.
```yaml
# instruments/keysight/n5183b.yaml — the base (id: n5183b)
manufacturer: Keysight
model: "N5183B"
type: rf_signal_generator
channels:
  "1": {terminals: [signal], connector: sma}
  "2": {terminals: [signal], connector: sma}
capabilities:
  - function: rf_cw
    direction: output
    signals:
      power: {range: {low: -20, high: 20, unit: dBm}}
```

```yaml
# instruments/keysight/n5183b_opt_521.yaml — the +Option 521 variant
base: n5183b                         # ← merge on top of this instrument definition
model: "N5183B-521"
capabilities:
  - function: rf_cw
    direction: output
    signals:
      power: {range: {low: -20, high: 25, unit: dBm}}    # higher output, same shape
```

`base:` names another instrument definition by its id (file name); it resolves only to a definition file inside the project's `instruments/` folder. The shipped `generic_*` definitions are templates, not base targets — copy one into `instruments/` first with `testerkit instrument new` (see [Starting from a template](#starting-from-a-template)). Circular inheritance and missing-base references fail to load, naming the offending `base:`.

**What `base:` merges and what it replaces:**

- `channels` and `attributes` merge by name. An entry with the same name replaces the inherited entry whole, a new name adds an entry, and `name: null` removes the inherited entry. Removing a name the base lacks is an error.
- Every other key the variant states replaces the base's value whole — `capabilities` (a list) and `interfaces` included. A variant that changes one capability restates the whole `capabilities` list.
- Keys the variant does not state are inherited, `model` and `driver` too. A variant states its own `model`, otherwise it carries the base's.

```yaml
# instruments/keysight/n5183b_no_ch2.yaml — drop one inherited channel
base: n5183b
model: "N5183B-1CH"
channels:
  "2": null
```

## Starting from a template

Six generic definitions ship with TesterKit as templates: `generic_dmm`, `generic_psu`, `generic_oscilloscope`, `generic_eload`, `generic_fgen`, `generic_smu`. They are not looked up at run time. Copy one into the project:

```cli
$ testerkit instrument new bench_dmm --from generic_dmm
```

`NAME` defaults to the template id and must be a plain id (letters, digits, `_` and `-`); the command refuses to overwrite an existing file. `testerkit init`'s starter copies `generic_psu` and `generic_dmm`.

A template's `model:` is empty, so a role built on an unedited copy accepts whatever instrument answers at its resource. Set `model:` to the real model (for example `"34461A"`) to have the run stop when a different instrument answers; see [the identity check](../../tutorial/07-real-instruments.md#identity-check).

## Inspecting definitions

| Command | Does |
|---|---|
| `testerkit instrument list [--json]` | Lists definitions in `instruments/`; a file that fails to load is listed with its problem |
| `testerkit instrument show NAME` | Prints the resolved definition (`base:` chain applied) as YAML in authoring syntax: defaults, empty fields and computed fields are left out, and a band row with rows nested inside it carries a `# minus bands[N]` note. The output leaves out `base:` and starts with a comment naming each file it merged |
| `testerkit instrument new [NAME] --from TEMPLATE` | Copies a template into `instruments/` |
| `testerkit instrument datasheet YAML_PATH` | Writes a formatted datasheet (HTML or PDF) from a definition file |

HTTP: `GET /api/instruments` (definitions and load problems), `GET /api/instruments/{id}`, `GET /api/instruments/types`.

## Same quantity, different roles

The same physical quantity can be a signal, condition, control, or attribute depending on its role. The decision question: **"If I remove this, does the capability still make sense?"** No → `signal`. Yes → one of the supporting three.

| Quantity | Signal | Condition | Control | Attribute |
|---|---|---|---|---|
| **Frequency** | `function: frequency` (counter), `reference_clock`, `rf_cw` / `rf_sweep` carrier | Affects accuracy of AC measurements | `function: waveform` (user dials freq, output is voltage) | Fixed bandwidth, sample rate |
| **Voltage** | DMM, PSU, scope waveform | Input voltage affects output accuracy | — | Max input voltage, trigger threshold |
| **Current** | DMM, SMU, electronic load | Load current derates PSU output | — | Max output current limit |
| **Temperature** | `function: temperature` (probe, controller readback) | Operating range for guaranteed specs | Setpoint on temperature controller | — |
| **Power** | `rf_power`, `dc_power`, power meter | — | — | Max dissipation rating |
| **Phase** | `function: phase` (lock-in, VNA) | — | — | Orthogonality error |
| **Impedance** | `function: impedance` (LCR meter) | — | User-selectable (50Ω/1MΩ) | Fixed output impedance |

## What station matching reads

Station matching compares each part characteristic's function, direction and range against the definition's capabilities. Ranges are compared in standard units, so a `mA` range matches against an `A` capability. Accuracy and resolution tiers, characteristic-level bands, and `attributes` are not read by matching. An operating point that no band covers, with no top-level value to fall back on, is reported `unspecified`: a warning outside production, an error at run start in production. See [Capabilities](../../concepts/configuration/capabilities.md) for the matching model.

## Validating a definition

```cli
$ testerkit instrument list
$ testerkit instrument show n5183b_opt_521
```

`instrument list` shows every file that loads and names the problem for every file that does not. `instrument show` prints the resolved definition, merged with the definitions it builds on, in the syntax you would write in the file: defaults, empty fields and computed fields are left out, and a band row with rows nested inside it carries a `# minus bands[N]` note. The output leaves out `base:` and starts with a comment naming each file it merged, for example `# n5183b_opt_521 (instruments/n5183b_opt_521.yaml), built on n5183b (instruments/n5183b.yaml)`. A second comment line names the folder those paths are relative to: the project folder, or the current folder when no `testerkit.yaml` is found. The loader names the offending field on type / shape mismatches (extra keys, wrong type, missing required field), and on the semantic check that a name does not appear in more than one of `signals` / `conditions` / `controls` on the same capability.

## Comments policy

No comments in definition YAML that carry spec data. All metadata belongs in the schema — extend the model rather than dropping a `#` note.

## See also

- [Instrument definition cookbook](cookbook.md) — worked recipes per datasheet shape
- [Capabilities](../../concepts/configuration/capabilities.md) — what definitions enable (matching, profile selection)
- [Tutorial: capabilities](../../tutorial/08-capabilities.md) — introduces the schema in context
- [Models reference](../data/models.md) — full Pydantic model surface
