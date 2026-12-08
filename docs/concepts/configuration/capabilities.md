# Capabilities

**Capabilities** describe what instruments can do and what parts need. The capability system enables automatic matching between parts and stations using a signal-parameter model inspired by ATML (Automatic Test Markup Language) and IEEE 1641.

## The problem

A Keysight 34461A datasheet says it can measure "DC Voltage: 100 mV to 1000 V, 0.0035% + 0.0006% accuracy, 6.5-digit resolution." A part spec says "3.3 V output, ±5% tolerance." How do we connect these two worlds in a machine-readable way so the system can automatically determine whether a given instrument can test a given part?

We need a shared language that works for both sides. That language is `Capability`.

## What Is a Capability?

A capability has three core fields:

| Field | Examples | Description |
|-----------|---------|-------------|
| `function` | dc_voltage, ac_voltage, resistance, waveform, s_parameters, phase_noise, ... | Named measurement function |
| `direction` | input, output, bidir, transform | Does it measure, source, or transform? |
| `signals/conditions/controls/attributes` | voltage: {range: 0-1000V}, bandwidth: {value: 50MHz} | Named signal parameters organized by semantic role |

### Model Hierarchy

```text
Capability (base)
├── InstrumentCapability    — adds channels, readback
└── PartCharacteristic   — adds pin / pins / net / signal_group, datasheet_ref
```

Every part characteristic must name at least one physical interface (`pin`, `pins`, `net`, or `signal_group`) — TesterKit won't load one without it.

Both share the same `function + direction + signals/conditions/controls/attributes` core. Direction always describes the hardware it's on: "input" means "this device receives/sinks signal."

### Example: DMM Capabilities

```yaml
# instruments/keysight_34461a.yaml
manufacturer: Keysight
model: "34461A"
type: dmm

capabilities:
  - function: dc_voltage
    direction: input      # Instrument measures (receives signal)
    signals:
      voltage:
        range: {low: 0.0001, high: 1000, unit: V}
        accuracy: {pct_reading: 0.0035, pct_range: 0.0006}
        resolution: {digits: 6.5}

  - function: dc_current
    direction: input
    signals:
      current:
        range: {low: 0.000001, high: 10, unit: A}

  - function: resistance
    direction: input
    signals:
      resistance:
        range: {low: 0.01, high: 100000000, unit: ohm}
```

### Example: Power Supply Capabilities

```yaml
# instruments/keysight_e36312a.yaml
manufacturer: Keysight
model: E36312A
type: psu

# Top-level structured channels describe physical topology
channels:
  "1": {terminals: [hi, lo], connector: binding_post, ground: floating}
  "2": {terminals: [hi, lo], connector: binding_post, ground: floating}

capabilities:
  - function: dc_voltage
    direction: output     # Instrument sources (provides signal)
    signals:
      voltage:
        range: {low: 0, high: 30, unit: V}
      current:
        range: {low: 0, high: 5, unit: A}
    channels: ["1", "2"]  # References to top-level channel keys

  - function: dc_voltage
    direction: input      # Built-in readback meter
    readback: true        # Marks a built-in readback meter
    signals:
      voltage:
        range: {low: 0, high: 30, unit: V}
    channels: ["1", "2"]
```

## Direction Pairing

The key insight is that **directions pair** between parts and instruments:

```text
Part Characteristic          Required Instrument Capability
─────────────────────          ────────────────────────────────
output_voltage (OUTPUT)   →    dc_voltage (INPUT) — need to measure
input_voltage (INPUT)     →    dc_voltage (OUTPUT) — need to source
```

### Why This Works

When a part **outputs** voltage, the instrument needs to **input** (measure) that voltage.

When a part **inputs** power, the instrument needs to **output** (source) that power.

```text
Part (UUT)                    Instrument
────────────                     ──────────

output_voltage ────signal───►    DMM (measures dc_voltage)
   (OUTPUT)                      (INPUT)

                  ◄───power────  PSU (sources dc_voltage)
input_voltage                    (OUTPUT)
   (INPUT)
```

You always write `direction` from the point of view of the hardware it sits on: `input` means that device receives signal, `output` means it sources signal — the same on a part or an instrument. The matcher pairs an OUTPUT on one side with an INPUT on the other.

## Capability Matching

Capabilities can be compared in five tiers, from function-only down through accuracy and resolution. Station matching (`find_compatible_stations`, `check_station_compatibility`, and the `/api/match` endpoint) compares **function, direction and range** only. Range is compared in the standard unit of its quantity, so an instrument range in `mV` contains a requirement in `V`. Station matching does not read:

- accuracy or resolution (tiers 4 and 5)
- the `bands` on a part characteristic (its per-condition limits and accuracy rows)
- `attributes` (bandwidth and the other fixed facts)

Accuracy and resolution are used only when recommending instruments from the project's instrument definitions. A station matches when its instruments cover every characteristic's function, direction and range, whatever their accuracy:

1. **Function match** — instrument has same `MeasurementFunction` as requirement
2. **Direction match** — directions pair correctly (part OUTPUT ↔ instrument INPUT, and vice versa). A `bidir` instrument satisfies any part direction; a `bidir` part needs a `bidir` instrument; a `transform` part pairs only with a `transform` or `bidir` instrument.
3. **Parameter range containment** — instrument's parameter ranges contain required values
4. **Accuracy** — instrument accuracy must be better than required (condition-aware via [`SpecBand`](../../reference/data/models.md), the value-plus-condition record)
5. **Resolution** — instrument resolution must meet or exceed required

```python
from testerkit.matching.service import find_compatible_stations
from testerkit.store import get_part

# Load by id (`get_part` looks up `parts/<id>.yaml` from the project root).
# Use `load_part(Path(...))` when you have an explicit path on disk.
part = get_part("power_board")
matches = find_compatible_stations(part)   # takes the loaded PartDefinition object

for match in matches:
    print(f"{match.station_id}: {'Compatible' if match.compatible else 'Missing capabilities'}")
```

### Unspecified operating points

An instrument signal can carry `bands` with no top-level `range`, `accuracy` or `resolution` to fall back on. If the requirement's operating point (its signal value plus its conditions) lies in a gap between those bands, nothing the instrument states covers it. Matching still counts the capability as a match on function, direction and range, and lists the gap in the match result's `problems`:

```text
psu dc_voltage_output voltage: unspecified at voltage=5, temperature=150; no band covers this point
```

A phase that requires `bands_covered` ([Phase requirements](../../reference/configuration.md#phase-requirements)) checks this once, at start, after collection and before step 1, against the part and station it is about to use. A gap stops the run and the error lists each one. The requirement is in no built-in list; a phase that does not require it does not check, and the gaps still show in the match report.

A point that lacks a condition name the bands use is reported as "can't check" instead, with both name lists:

```text
psu dc_voltage_output voltage: can't check: the instrument's bands use `frequency`; the part gives `freq`, `voltage`
```

It is a warning when `bands_covered` is required, and does not stop the run. Gaps and unchecked points always show in the match report (`/api/match`, MCP `match`) and on the part's Stations page, under each station.

The error's fix is to add a band for that point, or a top-level value the bands fall back to. `GET /api/match?part_definition=P&station_definition=S` returns the same list as `problems`.

### Matching Algorithm

```python
# Part characteristic
char = part.characteristics["output_voltage"]
# function: dc_voltage, direction: OUTPUT

# Matching wraps characteristics into CapabilityRequirement
# Direction stays as-is (OUTPUT) — the matcher pairs the part's OUTPUT with the DMM's INPUT

# Station instrument provides:
# function: dc_voltage, direction: INPUT, signals: {voltage: {range: 0-1000V}}
# → Function match ✓, Direction pair (OUTPUT↔INPUT) ✓, Range contains 3.3V ✓
# → MATCH!
```

## MeasurementFunction

The `MeasurementFunction` enum provides fine-grained signal identification, aligned with IVI (Interchangeable Virtual Instrument Foundation) instrument class specifications:

| Function | Description | Typical Instrument |
|----------|-------------|--------------------|
| **Basic Electrical** | | |
| `dc_voltage` | DC voltage measurement/sourcing | DMM, PSU |
| `ac_voltage` | AC voltage measurement | DMM |
| `dc_current` | DC current measurement/sourcing | DMM, PSU, SMU |
| `ac_current` | AC current measurement | DMM, clamp meter |
| `dc_power` | DC power measurement/calculation | SMU, derived |
| `ac_power` | AC power measurement | Power meter |
| `resistance` | 2-wire resistance | DMM |
| `resistance_4w` | 4-wire resistance | DMM |
| `capacitance` | Capacitance measurement | LCR meter, DMM |
| `inductance` | Inductance measurement | LCR meter |
| `impedance` | Impedance measurement | Impedance analyzer |
| **RLC Parameters** | | |
| `quality_factor` | Quality factor (Q) | LCR meter |
| `dissipation_factor` | Dissipation factor (D) | LCR meter |
| **Time/Frequency** | | |
| `frequency` | Frequency measurement | DMM, counter |
| `period` | Period measurement | Counter |
| `time_interval` | Time interval between events | Counter |
| `pulse_width` | Pulse width measurement | Counter, scope |
| `duty_cycle` | Duty cycle measurement | Counter, scope |
| `phase` | Phase measurement | Counter, scope |
| **Waveform** | | |
| `waveform` | Time-domain waveform capture/generation | Oscilloscope, FGen |
| **Edge Timing** | | |
| `rise_time` | Rise time measurement | Oscilloscope |
| `fall_time` | Fall time measurement | Oscilloscope |
| **RF Measurements** | | |
| `rf_power` | RF power measurement | Power meter |
| `rf_cw` | CW signal generation | RF signal generator |
| `s_parameters` | S-parameter measurement | VNA |
| `spectrum` | Frequency-domain analysis | Spectrum analyzer |
| `phase_noise` | Phase noise measurement | Signal/spectrum analyzer |
| `noise_figure` | Noise figure measurement | NF analyzer |
| `harmonics` | Harmonic distortion | Spectrum analyzer |
| **Digital/Logic** | | |
| `digital_pattern` | Digital pattern generation/capture | Logic analyzer, pattern gen |
| `digital_io` | Digital I/O, GPIO | Digital I/O card |
| `serial_data` | Serial protocol decode | Logic analyzer |
| **Signal Integrity** | | |
| `jitter` | Jitter measurement | Oscilloscope, TIA |
| `eye_diagram` | Eye diagram analysis | Oscilloscope |
| `power_quality` | Power quality analysis | Power analyzer |
| **Miscellaneous** | | |
| `temperature` | Temperature measurement | DMM (RTD/TC), chamber |
| `diode` | Diode test | DMM |
| `continuity` | Continuity test | DMM |
| `optical_power` | Optical power measurement | Optical power meter |
| `wavelength` | Wavelength measurement | Optical spectrum analyzer |
| `magnetic_field` | Magnetic field measurement | Gaussmeter |
| `position` | Position/displacement | Encoder, stage controller |

The `transform` direction is used for signal-path components (amplifiers, filters, mixers) that modify signals rather than measuring or sourcing them.

Each function names one measurement precisely — a DMM measuring `dc_voltage` and a scope capturing `waveform` are separate functions.

### Waveform Shapes

For function generators and waveform sources, the `MeasurementFunction.WAVEFORM` is used with a `WaveformShape` parameter to specify supported shapes:

```yaml
# instruments/generic_fgen.yaml (under capabilities[]:)
# Function generator waveform shapes: the options of a `waveforms` attribute
attributes:
  waveforms:
    options: [sine, square, triangle, ramp, pulse, arbitrary, noise, dc]
```

Per IEEE 1641 (the test-vocabulary standard underlying ATML), waveform shapes are **characteristics of the signal**, not distinct signal types. Function generators should have a single `function: waveform` capability rather than separate capabilities for each shape.

## Typed Collections

Each capability organizes parameters into four semantic categories:

| Collection | Purpose | Examples |
|-----------|---------|----------|
| `signals` | What's being measured/sourced | voltage, current, resistance — has range, accuracy, resolution |
| `conditions` | Operating conditions affecting accuracy | frequency, temperature, load — range only, used for SpecBand matching |
| `controls` | User knobs that can be configured | attenuation, filter_type, range_select — range or options |
| `attributes` | Fixed facts about the capability | bandwidth, max_frequency — fixed value, no comparison needed |

### Why four separate collections?

Each collection has a well-defined purpose:

- **Signals** participate in matching and have accuracy/range specs.
- **Conditions** appear in SpecBand `when:` constraints but don't participate directly in matching logic.
- **Controls** are user-configurable but don't affect the fundamental capability.
- **Attributes** are hardware facts (e.g. scope bandwidth). They are never measured, and station matching does not compare them today.

A name can't appear in more than one of `signals` / `conditions` / `controls` — TesterKit won't load a capability with that overlap. A name in `attributes` doesn't collide with the others.

### Condition-Dependent Specs (SpecBand)

Instrument accuracy often varies with operating conditions. A DMM's AC voltage accuracy depends on the input frequency. A `SpecBand` captures this:

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
signals:
  voltage:
    range: {low: 0.1, high: 750, unit: V}
    accuracy: {pct_reading: 0.07, pct_range: 0.02}  # default
    bands:
      - when:
          frequency: {low: 3, high: 5, comparator: GELT, unit: Hz}
        accuracy: {pct_reading: 0.35, pct_range: 0.03}
      - when:
          frequency: {low: 5, high: 300, comparator: GELT, unit: Hz}
        accuracy: {pct_reading: 0.07, pct_range: 0.02}
      - when:
          frequency: {low: 300, high: 300000, unit: Hz}
        accuracy: {pct_reading: 0.14, pct_range: 0.05}
conditions:
  frequency:
    range: {low: 3, high: 300000, unit: Hz}
```

The `when:` keys are condition names. They can be the names of sibling `signals`, `conditions` and `controls` on the parent capability, or any other name; a name is matched exactly against the same name in the requirement, with no synonyms. Multiple keys are ANDed (all must match). A bound is `{low, high, comparator, unit}` and includes both ends unless `comparator` says otherwise; bands that overlap must be nested, so rows that meet at an edge (5 Hz above) end the first with `comparator: GELT`. When no band matches, the top-level accuracy/resolution applies as a default.

### Condition names and units

```yaml
# instruments/acdmm_khz.yaml
manufacturer: Acme
model: AC2
type: dmm

capabilities:
  - function: ac_voltage
    direction: input
    signals:
      voltage:
        range: {low: 100, high: 750000, unit: mV}
        accuracy: {pct_reading: 0.07}
        bands:
          - when:
              frequency: {low: 1, high: 20, unit: kHz}
            accuracy: {pct_reading: 0.35}
    conditions:
      frequency:
        range: {low: 3, high: 300000, unit: Hz}
```

A requirement at `frequency` 5000 Hz (or 5 kHz) selects the 0.35% band. A requirement that names the condition `freq` selects no band: the name is `frequency` or it is a different condition.

Units follow the bound's `unit:`:

- When both sides declare a unit of one quantity, the compare runs in the base unit of that quantity. A band in `kHz` matches a requirement in `Hz`; a band in `mV` matches a requirement in `V`.
- Conversion applies to `when:` bounds and to signal range containment in station matching: a requirement of 0.5 V falls inside an instrument range written as 0 to 1000 `mV`.
- Units of different quantities for one name (`kHz` in one band, `V` in another) fail at load, naming both.
- A bound with no `unit:` takes the unit of the sibling signal, condition or control of the same name (its range `unit:`); with no sibling it is read as a number in the base unit.

A project can list the condition names it uses under `dimensions:` in `testerkit.yaml`. The list is opt-in; each name takes an optional `description:`:

```yaml
# testerkit.yaml (under dimensions:)
dimensions:
  supply_ripple: {description: Ripple at the supply pin}
  fan_speed:
```

A `when:` name that is close to a listed name, and is not one itself, warns at load (`` `when:` name 'suply_ripple' is close to the project name 'supply_ripple' ``). A name the list does not contain and is not close to any listed name loads without a warning, and a project with no `dimensions:` is never warned. See [Names and units](../../reference/configuration.md#names-and-units) for the `units:` and `dimensions:` fields.

## Channel Specification

Channels describe the physical topology of each instrument channel:

```yaml
# instruments/keysight_e36312a.yaml (under channels:)
channels:
  "1":
    label: "6V/5A Output"
    terminals: [hi, lo, sense_hi, sense_lo]  # Physical terminals
    connector: binding_post                   # Connector type
    ground: floating                          # Isolated from other channels
  "2":
    terminals: [hi, lo]
    connector: binding_post
    ground: floating

# On capabilities, channels is a plain list of keys:
capabilities:
  - function: dc_voltage
    direction: output
    channels: ["1", "2"]  # Which channels support this capability
```

## Three levels of instrument data

Capability data lives at three levels:

```text
instruments/keysight_34461a.yaml   ← Instrument definition: "what can this MODEL do" (file name = id)
assets/keysight_34461a_MY12345678.yaml ← One physical copy: serial_number, cal_due, cal_last (found by definition + serial)
stations/bench_01.yaml             ← Project-local: type, driver, resource_name, definition
```

When a station role has `definition: keysight_34461a`, the matching engine resolves capabilities from that instrument definition, so each station file does not repeat the range and accuracy data. Definitions are looked up in the project's own `instruments/` folder only. The six shipped `generic_*` definitions (`generic_dmm`, `generic_psu`, `generic_oscilloscope`, `generic_eload`, `generic_fgen`, `generic_smu`) are templates: `testerkit instrument new --from generic_dmm` copies one into `instruments/`, and `testerkit init --tier bench` copies `generic_psu` and `generic_dmm`. A role's `type` may be left out when its `definition` names one; a role with neither is a configuration error.

A definition's `type` is an advisory instrument class. A synonym (`scope`, `fgen`, `eload`, `power_supply`) loads with a warning and is stored as the canonical name (`oscilloscope`, `function_generator`, `electronic_load`, `psu`). A definition can build on another in the same `instruments/` folder with `base:`; see the [instrument definition schema](../../reference/instruments/schema.md).

## Using the Matcher

Station matching reads each station instrument's `definition:`; an instrument with no `definition:` is skipped with a warning.

### Python API

```python
from testerkit.matching.service import find_compatible_stations, check_station_compatibility

# Find all compatible stations (takes the loaded PartDefinition object)
matches = find_compatible_stations(part)

# Check specific station — takes id strings, returns MatchSingleResponse | None
result = check_station_compatibility(part_id, station_id)
if result and not result.compatible:
    for missing in result.missing:
        print(f"Missing: {missing}")
```

`find_compatible_stations(part)` takes a loaded `PartDefinition` object and returns a `list[StationMatch]`. `check_station_compatibility(part_id, station_id)` takes id strings and returns the `GET /api/match` object for one station, or `None`: the station's coverage row (`id`, `name`, `location`, `coverage`, `satisfied`, `total`, `missing`, `problems`, `unchecked`) plus `compatible` and `matches`. Its `missing` value is a list of text lines such as `waveform output`; `matches` names the role, capability and channel that covers each requirement.

### HTTP API

```bash
# Check specific station
curl "http://localhost:8000/api/match?part_definition=power_board&station_definition=bench_1"
```

## Where this model comes from

The capability model draws on established test standards: signal-oriented thinking from IEEE 1641 (capabilities describe signals, not instruments; waveform shapes are parameters, not types), the comparator types and direction-pairing concept from ATML / IEEE 1671, and function names from the IVI Foundation instrument classes (DMM, Scope, FGen, DCPwr, RFSigGen). Parts and instruments use the same model, so matching pairs them directly — no translation step.

## Custom Instruments

When adding custom instruments, define their capabilities using the function-parameter model:

```yaml
# instruments/temp_logger.yaml
manufacturer: Acme
model: TL-8
type: temp_logger
name: Custom Temperature Logger

channels:
  "T1": {terminals: [signal], connector: terminal_block, ground: shared}
  "T2": {terminals: [signal], connector: terminal_block, ground: shared}
  "T3": {terminals: [signal], connector: terminal_block, ground: shared}
  "T4": {terminals: [signal], connector: terminal_block, ground: shared}
  "T5": {terminals: [signal], connector: terminal_block, ground: shared}
  "T6": {terminals: [signal], connector: terminal_block, ground: shared}
  "T7": {terminals: [signal], connector: terminal_block, ground: shared}
  "T8": {terminals: [signal], connector: terminal_block, ground: shared}

capabilities:
  - function: temperature
    direction: input
    signals:
      temperature:
        range: {low: -200, high: 850, unit: "°C"}
    channels: ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"]
```

## The full picture

```text
Instrument definition (instruments/full_dmm.yaml) — what an instrument CAN do
─────────────────────────────────────────────────────────────────────────────
manufacturer: Acme
model: FD1
type: dmm
channels:
  "1": {terminals: [hi, lo], connector: binding_post, ground: shared}

capabilities:
  - function: dc_voltage        ─┐
    direction: input             │  Capability
    signals:                     │  (shared base class)
      voltage:                   │
        range: {low: 0, high: 1000, unit: V}
        accuracy: {pct_reading: 0.0035}
        resolution: {digits: 6.5}

Part spec (parts/power_board.yaml) — what the UUT NEEDS tested
──────────────────────────────────────────────────────────────
name: DC-DC Power Board
pins:
  VOUT: {designator: "J1.3", net: "VOUT_3V3", type: signal}

characteristics:
  rail_3v3:
    function: dc_voltage          ─┐
    direction: output              │  PartCharacteristic
    pin: VOUT                      │  (extends Capability)
    signals:                       │
      voltage:                     │
        value: 3.3                 │
        unit: V                    │
    bands:                         │
      - when:                      │
          load: {low: 0, high: 1}   │
        accuracy: {pct_reading: 5.0}

Matching: dc_voltage OUTPUT ↔ dc_voltage INPUT
          3.3 V within 0–1000 V range
          MATCH (station matching stops at range; the
          0.0035% vs 5% accuracy comparison is not made today)
```

## Next Steps

- [Fixtures](fixtures.md) — Mapping UUT pins to instruments
- [Architecture](../overview/architecture.md) — System data flow
- [Custom drivers](../../how-to/configuration/custom-drivers.md) — Creating custom drivers
