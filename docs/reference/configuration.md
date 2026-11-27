# Configuration reference

TesterKit uses YAML files for every config surface, validated by Pydantic models. This page enumerates the files, their canonical locations, and the shape of each. Most models reject unknown fields — typos like `descriptin:` fail the load with a clear error pointing at the offending key. (One exception: per-test `mocks:` entries deliberately allow arbitrary keys so they can be forwarded to the underlying mock.) A station, fixture, part or instrument definition has no `id:` key — the file name is the id, and an `id:` line is a load error that names the fix.

For the full field-by-field reference of each model, see [models.md](data/models.md). For deep-dive references on catalog YAML and profile resolution, see the dedicated pages linked from each section.

## YAML files at a glance

<!-- GENERATED:configuration-file-index:start -->
| File | Pydantic model | What it carries |
|---|---|---|
| `testerkit.yaml` | [`ProjectConfig`](data/models.md#model-projectconfig) | Project root — names, defaults, profiles, multi-site knobs. |
| `stations/<id>.yaml` | [`StationDefinition`](data/models.md#model-stationdefinition) | Concrete station deployment — instruments, drivers, resources. |
| `fixtures/<id>.yaml` | [`FixtureDefinition`](data/models.md#model-fixturedefinition) | UUT-pin ↔ instrument-channel routing (single-UUT) or per-site routing (multi-UUT). |
| `parts/<id>.yaml` | [`PartDefinition`](data/models.md#model-partdefinition) | Part specification — pins, signal groups, characteristics. |
| `tests/test_<name>.yaml` | [`SidecarConfig`](data/models.md#model-sidecarconfig) | Sidecar test config co-located with `tests/test_<name>.py` — sweeps, limits, mocks, retry, prompts. |
| `instruments/<vendor>/<model>.yaml` | [`InstrumentDefinition`](data/models.md#model-instrumentdefinition) | Instrument capability catalog — see [the catalog schema](catalog/schema.md) for the full reference. |
| `assets/<id>.yaml` | [`InstrumentAssetFile`](data/models.md#model-instrumentassetfile) | Asset file — one physical instrument's identity and calibration. |
<!-- GENERATED:configuration-file-index:end -->

## Project — `testerkit.yaml` {#project-testerkit-yaml}

The project root. Lives at the repo root; every other YAML resolves relative to it. Validated by [`ProjectConfig`](data/models.md#model-projectconfig).

```yaml
name: my_project                  # required — project name
data_dir: data                    # optional — runs/, events/, channels/ subtree, relative to this file (default: the global per-user data directory, or `$TESTERKIT_HOME/data` when set)
default_station: bench_1          # optional — used when no --station and no hostname match; a name with no file is an error
default_fixture: power_board_fix  # optional — fallback when no --fixture and no profile binds one
default_profile: production       # optional — fallback when no --test-profile
mock_instruments: false           # optional — global mock toggle (CLI: --mock-instruments)

profiles:                         # optional — named ProfileConfig blocks (see below)
  production:
    description: "Production line config"
    facets: {phase: production}
    runner:
      markexpr: "not slow"

runner: {}                        # optional — dict[str, Any] consumed by the active runner's plugin

required_inputs:                  # optional — dict[name, PromptConfig] (operator-input prompts)
  operator_id:
    message: "Scan operator badge"
    prompt_type: input

multi_site:                       # optional — multi-UUT orchestrator knobs
  child_grace_seconds: 5.0        # seconds from SIGTERM to SIGKILL per child pytest

dimensions:                       # optional — extra condition names for `when:` (see Names and units)
  supply_ripple: {unit: V}
units:                            # optional — extra unit symbols
  krpm: {quantity: frequency}
```

- `runner:` is `dict[str, Any]` (default `{}`). It is *not* a string. The active runner's plugin validates the block against its own schema.
- `required_inputs:` is `dict[str, PromptConfig]`, not a list.
- Each `default_*` key is a fallback behind an explicit choice; the three differ when nothing is found:
  - `default_station` applies when there is no `--station` and no `hostname:` match. A name with no station file stops the run with an error listing the stations found. With no `default_station`, the project's only station definition is used; several definitions and nothing to choose between them stop the run. See [How one station is chosen](../concepts/configuration/stations.md#how-one-station-is-chosen).
  - `default_fixture` applies when there is no `--fixture` and the active profile names no fixture. A name with no file is skipped; the only file in `fixtures/` is used if there is exactly one, otherwise the run has no fixture.
  - `default_profile` applies to a bare `pytest` (no `--test-profile`, no facet flag, no `--no-test-profile`) in a project that declares profiles. Without it, no profile applies.

### Profile blocks under `profiles:`

A profile is a [`ProfileConfig`](data/models.md#model-profileconfig) — same flat shape as a test entry (limits / sweeps / mocks / retry / prompts apply session-wide), plus profile-only metadata. Selected at session start via `--test-profile <name>` or the `default_profile`.

```yaml
profiles:
  thermal_extended:
    description: "85 °C soak + adjacent retry on flaky thermal probe"
    facets: {phase: thermal, lab: bench_a}    # dimension-tagged for filtering
    extends: production                       # parent profile — last-wins merge
    stations: [thermal_bench]                 # station definitions this profile accepts; the selected station must be listed
    fixture: thermal_fixture_v2               # bind to a Fixture (CLI --fixture wins)
    runner:
      markexpr: "thermal"
      markers:                                # ecosystem markers applied via the cascade
        - flaky:
            reruns: 2
    limits:                                   # session-wide limits
      output_voltage: {low: 3.2, high: 3.4, unit: V}
    tests:                                    # recursive per-class / per-method overrides
      test_thermal:
        sweeps:
          - {temperature: [25, 85]}
```

`extends:` chains are walked parent-first; leaves carry only deltas. A profile with no `facets:` cannot be picked by a facet flag such as `--test-phase`, but `--test-profile <name>` selects any profile by name, with or without `facets:`. See [how-to/profiles.md](../how-to/execution/profiles.md) for the workflow.

## Station — `stations/<id>.yaml` {#station-yaml}

Concrete station deployment. Validated by [`StationDefinition`](data/models.md#model-stationdefinition). The file name is the station's id.

```yaml
name: "Bench 1"                   # required — display name
base: bench_01                    # optional — another station definition this one builds on
hostname: bench-01.lab            # optional — auto-matches socket.gethostname() at session start
location: "Lab 3, Rack B"
timezone: America/Denver          # optional — IANA zone of the site; new runs take their UTC offset from it instead of the machine's clock (see Operator UI → Measurements, station days)
description: "RF + thermal characterization bench"

instruments:                      # dict[role, StationInstrumentConfig]; the key is the role name
  dmm:
    type: dmm                     # required — what kind of instrument fills the role
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP0::192.168.1.50::INSTR"   # passed to the driver class as its first argument
    definition: keysight_34461a   # optional — catalog entry for this instrument model
    serial_number: "MY12345678"   # optional — the unit this role is meant to hold (stored, not yet checked)
    mock: false                   # true = substitute a mock returning mock_config values for the real driver
    mock_config:                  # keys are driver METHOD NAMES (not signal names)
      measure_dc_voltage: 3.31
      measure_current: 0.105
    description: "Lab calibrated 2026-04-12"

  psu:
    type: psu
    driver: pymeasure.instruments.rigol.RigolDP832
    resource_name: "USB0::0x1AB1::0x0E11::DP8B240500001::INSTR"
```

- `base:` merges roles by name: a role the variant writes replaces the inherited one whole, a new name adds one, `<role>: null` removes one. See [Stations](../concepts/configuration/stations.md#a-station-design-built-on-another) and [Configuring stations](../how-to/configuration/configuring-stations.md#variants-with-base).
- `mock_config` keys are driver method names (`measure_dc_voltage`, `set_voltage`), not signal names. See [how-to/mock-mode.md](../how-to/configuration/mock-mode.md).
- `type:` loads with any string; the known values are the [`InstrumentType`](data/models.md#enum-instrumenttype) list.
- Validator: real-hardware instruments (`mock: false`) require at least one of `resource_name:` or `driver:`. Mock-only instruments don't.
- A channel is named by a fixture connection's `instrument_channel`, not on the station.

## Fixture — `fixtures/<id>.yaml` {#fixture-yaml}

UUT-pin ↔ instrument-channel routing. Validated by [`FixtureDefinition`](data/models.md#model-fixturedefinition).

Single-UUT — top-level `connections:`:

```yaml
name: "Power Board Test Fixture"
part_id: power_board                   # specific part (preferred)
part_family: power_boards              # OR part family for shared fixtures
part_revision: rev_a                   # optional — refinement
stations: [bench_01, bench_hv]            # station definitions this fixture accepts (a variant passes when its base is listed)
uut_resource: "/dev/ttyUSB0"           # optional — UUT control connection
description: "Standard 4-rail board fixture"

connections:                           # dict[name, FixtureConnection]
  vout_measure:
    name: vout_measure                 # REQUIRED — must match the key
    instrument: dmm                    # role name on the station
    instrument_channel: "1"
    instrument_terminal: hi            # optional — hi / lo / sense_hi / sense_lo / signal / …
    uut_pin: VOUT                      # reference into PartDefinition.pins
    net: VOUT_3V3                      # optional — schematic net name
    function: dc_voltage               # optional — per-function disambiguation (DMM for DC, scope for AC)
    description: "Direct-wired DMM probe on VOUT"

  vout_switched:
    name: vout_switched
    instrument: dmm
    instrument_channel: "1"
    uut_pin: VOUT
    route:                             # optional — switch routing (SwitchRoute)
      switch: matrix                   # role name of the switch instrument
      channels: ["r0c0"]
      settling_ms: 10
```

Multi-UUT — top-level `sites:` instead of `connections:`:

```yaml
name: "Quad Power Board Fixture"
part_id: power_board
stations: [bench_4ch]
sites:                                 # list[FixtureSite] (ordered; index = position)
  - name: left                         # optional human label
    uut_resource: "/dev/ttyUSB0"       # per-site UUT connection
    description: "Bottom-left site"
    connections:
      vout_measure:
        name: vout_measure
        instrument: dmm
        instrument_channel: "1"
        uut_pin: VOUT
  - name: right
    uut_resource: "/dev/ttyUSB1"
    connections:
      vout_measure:
        name: vout_measure
        instrument: dmm
        instrument_channel: "2"
        uut_pin: VOUT
```

- `FixtureConnection.name` is required — there is no key-as-name auto-fill. Declare `name:` matching the dict key on every connection.
- `sites:` is an ordered list; each site's 0-based position is its `site_index` (never authored in YAML). The `name:` on a site is optional.
- `connections:` and `sites:` are mutually exclusive on a single `FixtureDefinition` — validator rejects both being set.

See [concepts/fixtures.md](../concepts/configuration/fixtures.md) for the design rationale, [how-to/multi-uut-testing.md](../how-to/execution/multi-uut-testing.md) for site workflow.

## Part — `parts/<id>.yaml` {#part-yaml}

Part specification. Validated by [`PartDefinition`](data/models.md#model-partdefinition). The file name is the part's id.

```yaml
name: "DC-DC Power Board"             # required
part_number: PWR-CONV-001             # optional — operator-facing uut_part_number (default: the file name)
base: power_board_base                # optional — inherits from another part (see Variants)
revision: rev_a
description: "5 V → 3.3 V buck converter"
datasheet: "docs/DS-power-board-001.pdf"
schematic: "docs/SCH-power-board-001.pdf"
driver: drivers.power_board.PowerBoard   # optional — dotted import path for UUT driver

pins:                                 # dict[key, Pin] — physical connection points
  VIN:
    designator: "J1.1"                # required — physical designator
    net: VIN_5V                       # schematic net name
    type: power                       # signal | power | ground | reference (default: signal)
    description: "5 V input"
  VOUT:
    designator: "J1.3"
    net: VOUT_3V3
    type: power
  GND:
    designator: "J1.2"
    type: ground

signal_groups:                        # dict[name, SignalGroup] — bus interfaces
  i2c_control:
    protocol: i2c                     # i2c | spi | uart | parallel | custom
    signals:
      - pin: SDA
        role: data
      - pin: SCL
        role: clock
    parameters:
      frequency: 100000

characteristics:                      # dict[name, PartCharacteristic]
  rail_3v3_output:
    function: dc_voltage              # MeasurementFunction enum
    direction: output                 # input | output | bidir | transform
    unit: V
    pin: VOUT                         # at least one of: pin, pins, net, signal_group
    datasheet_ref: "Table 4.2"
    bands:                            # list[SpecBand]
      - when:
          temperature: {low: 0, high: 70, unit: degC}
        value: 3.3
        accuracy: {pct_reading: 2.0}
      - when:
          temperature: {low: 70, high: 85, comparator: GTLE, unit: degC}
        value: 3.3
        accuracy: {pct_reading: 3.0}
```

- `bands:` lives inside each characteristic. There is no top-level `bands:` on `PartDefinition`.
- `PartCharacteristic` fields: `function`, `direction`, `unit`, `pin`, `pins`, `net`, `signal_group`, `datasheet_ref`, plus the inherited `signals`/`conditions`/`controls`/`attributes`/`bands` from `Capability`. There is no `channel:` / `channels:` / `schematic_ref:` on characteristics — the loader rejects unknown keys.
- `bands:` entries may overlap only when one lies wholly inside the other; the innermost band holds. A `when:` bound is `{low, high, comparator, unit}` (default comparator `GELE`, both ends included), a single value, or a list of values, and its name is a shipped or project dimension, or any name you write (see [Names and units](#names-and-units)).
- `pins:` entries take `designator`, `net`, `type` and `description`. A characteristic entry takes no `name:`: the entry's key is its name.
- `base:` lets a part inherit from another. The loader finds the base by file name anywhere under `parts/`; the same name in two files is a load error naming both. `pins`, `signal_groups` and `characteristics` merge by name (the variant's entry replaces the inherited one whole; `name: null` removes it); every other key the variant states replaces the base's, and keys it leaves out are inherited. Circular and missing-base references raise an error at load time.
- The part for a run is chosen by `--uut-part-number` (matched against `part_number:`), else the project's only part file.

See [tutorial/06-specifications.md](../tutorial/06-specifications.md) for the workflow and [how-to/spec-driven-testing.md](../how-to/execution/spec-driven-testing.md) for spec-driven verify.

## Sidecar — `tests/test_<name>.yaml` {#sidecar-yaml}

Co-located with each test module. Validated by [`SidecarConfig`](data/models.md#model-sidecarconfig). Top-level shape is the same as a `TestEntry`, plus a recursive `tests:` tree for per-class / per-method overrides.

```yaml
# tests/test_power.yaml — sibling to tests/test_power.py
limits:                               # dict[measurement_name, MeasurementLimitConfig]
  output_voltage: {low: 3.2, high: 3.4, unit: V}
  ripple_mv:    {high: 50, unit: mV, characteristic: ripple_spec}

sweeps:                               # list[SweepEntry] — vector cross-products
  - {vin: [4.5, 5.0, 5.5], load: [0.1, 0.5, 1.0]}

mocks:                                # list[MockEntry] — override a driver method per entry
  - target: psu.set_voltage
    return_value: null
  - target: dmm.measure_dc_voltage
    return_value: 3.31

characteristics: [rail_3v3_output]    # bind tests to part characteristics

connections: ["vout_measure"]         # constrain to a subset of fixture connections

retry:                                # RetryConfig
  max_retries: 2                      # not "max_attempts"
  delay: 1.0                          # seconds; not "delay_seconds"
  "on": [AssertionError, TimeoutError]  # quote the key: an unquoted on: is read as a boolean and the load fails; omitted = retry on any failure

prompts:                              # dict[id, PromptConfig]
  confirm_uut_seated:
    message: "Confirm UUT is seated correctly"
    prompt_type: confirm

runner: {}                            # opaque per-runner config

tests:                                # recursive — keyed by pytest node-id segment
  TestRails:                          # class-level entry — overrides apply to its methods
    limits:
      output_voltage: {low: 3.25, high: 3.35, unit: V}
    tests:                            # per-method entries live under another `tests:` key
      test_rail_under_load:           # most specific
        sweeps:
          - {load: [0.1, 1.0, 2.0]}
```

- `limits:` value shape: see [`MeasurementLimitConfig`](data/models.md#model-measurementlimitconfig). Supports direct `{low, high, nominal, unit}`, characteristic-driven `{characteristic, tolerance_pct}`, conditional `{bands: [...]}`, and `callable:`, each with an optional `guardband_pct` — see [how-to/limits.md](../how-to/execution/limits.md).
- `sweeps:` value shape is a list of dicts; each dict maps param name → list of values. Multiple dicts in the list compose as axes (cross-product).
- `retry:` field names are `max_retries` and `delay`, not `max_attempts` / `delay_seconds`. Write the third key as `"on":` — YAML reads a bare `on:` as the boolean `true`, and the sidecar then fails to load with `Keys should be strings`. Each entry in `on` is a regex matched against `"<ExceptionClassName>: <message>"`; see [markers](pytest/markers.md).

Resolution order for any field (least → most specific):

1. Inline `@pytest.mark.<name>(...)` decorator on the test's class
2. Inline `@pytest.mark.<name>(...)` decorator on the method
3. Sidecar file-level (top-level entry, applies to every test in the module)
4. Sidecar class-branch (`tests.<ClassName>`)
5. Sidecar per-test leaf (`tests.<ClassName>.tests.<method_name>`)
6. Profile chain (parent-first, last-wins) injected as markers at collection time

Sidecar entries override inline decorators because sidecar-derived markers are applied to test items *after* the inline ones, and the resolver walks markers in insertion order with last-wins.

CLI flags compose with this chain rather than overriding it wholesale. For example `--mock-instruments` overrides `ProjectConfig.mock_instruments`; `-k` / `-m` compose with `runner.keyword` / `runner.markexpr`.

See [pytest-native.md](overview/pytest-native.md) for pytest node IDs and [reference/markers.md](pytest/markers.md) for the full marker surface.

## Instrument definition — `instruments/<vendor>/<model>.yaml` {#catalog-yaml}

Instrument capability catalog. Validated by [`InstrumentDefinition`](data/models.md#model-instrumentdefinition). Full reference: [catalog-schema.md](catalog/schema.md); worked recipes: [catalog-cookbook.md](catalog/cookbook.md).

In brief — fields sit at the root, *not* under a `catalog_entry:` wrapper:

```yaml
manufacturer: Keysight
model: "34465A"
type: dmm
interfaces: [usb, lan, gpib]
channels:
  "1": {terminals: [hi, lo, sense_hi, sense_lo], connector: binding_post, ground: shared}
capabilities:
  - function: dc_voltage
    direction: input
    signals:
      voltage:
        range: {low: 0.0001, high: 1000, unit: V}
        accuracy: {pct_reading: 0.0024, pct_range: 0.0005}
```

Variant SKUs use a separate file with `base:` pointing at the parent — the loader merges capabilities by `(function, direction)` key and deep-merges signals/conditions/controls/attributes inside matching capabilities. See [catalog-schema.md#variants-option-codes](catalog/schema.md#variants-option-codes).

## Names and units

The shipped list of condition names (the `when:` keys with a standard unit) and units (what a `unit:` may be). Each name has either a standard unit or a list of named settings. Values a test sweeps for a known name are read in its standard unit, and a `when:` bound's `unit:` says what its own numbers are written in.

A project adds its own under `dimensions:` and `units:` in `testerkit.yaml`:

```yaml
units:
  krpm: {quantity: frequency}                # symbol: its quantity (a quantity in the units table below)
dimensions:
  supply_ripple: {unit: V}                   # a name with a standard unit
  fan_speed: {unit: krpm}
  load_mode: {values: [cc, cv], synonyms: [mode]}   # a name with named settings, and a synonym
```

- A dimension has exactly one of `unit:` (the standard unit: a unit symbol, with or without an SI prefix, such as `V` or `mV`) or `values:` (named settings).
- A project unit takes no SI prefixes (`si_prefix` is an error), and a symbol that already reads as a prefix on a shipped unit (`kV`) is an error.
- A project name or synonym cannot reuse a shipped name, a shipped synonym or another project name. A project synonym is a plain string.
- A `when:` key that is not a shipped or project name loads as written. A key that is a shipped synonym is rewritten to the standard name with a warning, and a key close to a shipped name warns and is kept. Two keys of one band that name the same dimension fail at load.
- `dimensions:` and `units:` are read from the `testerkit.yaml` of the project that holds the file being loaded, or of the pytest root during a run, so they apply when `pytest` starts in a subfolder.
- Units written with SI prefixes (`mV`, `kohm`) convert between each other; nothing else converts.

<!-- GENERATED:dimensions-table:start -->
| Name | Standard unit or values | Synonyms (removed after) |
|---|---|---|
| `frequency` | `Hz` | `freq` (2027-12-31) |
| `temperature` | `degC` | `temp` (2027-12-31) |
| `humidity` | `%RH` | `rh` (2027-12-31) |
| `calibration_interval` | `d` | `cal_interval` (2027-12-31) |
| `nplc` | `one` |  |
| `auto_zero` | `on`, `off` |  |
| `coupling` | `ac`, `dc` |  |
| `impedance` | `ohm` |  |
| `sense_mode` | `local`, `remote` |  |
| `sample_rate` | `Sa/s` |  |
| `bandwidth` | `Hz` |  |
| `filter` | `off`, `on` |  |
| `gate_time` | `s` |  |
| `acquisition_mode` | `normal`, `average`, `peak_detect`, `high_res` |  |
| `time_constant` | `s` |  |
| `signal_level` | `%` |  |
| `crest_factor` | `one` |  |
| `load` | `A` |  |
| `input_voltage` | `V` |  |
| `voltage` | `V` |  |
| `current` | `A` |  |
| `duty_cycle` | `%` |  |
| `slew_rate` | `V/s` |  |
| `settling_time` | `s` | `settle_time` (2027-12-31) |
| `sensor` | `rtd`, `thermocouple`, `diode`, `silicon`, `ingaas` |  |
| `wavelength` | `m` |  |
| `offset` | `Hz` |  |
| `carrier_frequency` | `Hz` |  |
| `offset_frequency` | `Hz` | `offset_freq` (2027-12-31) |
| `resistance` | `ohm` |  |
| `resistance_range` | `ohm` |  |
| `current_range` | `A` |  |
| `voltage_range` | `V` |  |
| `input_range` | `V` |  |
| `output_range` | `V` |  |
| `capacitance_range` | `F` |  |
<!-- GENERATED:dimensions-table:end -->

<!-- GENERATED:units-table:start -->
| Unit | Quantity | SI prefixes |
|---|---|---|
| `V` | voltage | yes |
| `Vpp` | voltage_peak_to_peak | yes |
| `A` | current | yes |
| `ohm` | resistance | yes |
| `S` | conductance | yes |
| `W` | power | yes |
| `Hz` | frequency | yes |
| `F` | capacitance | yes |
| `H` | inductance | yes |
| `s` | time | yes |
| `d` | time | no |
| `m` | length | yes |
| `L` | volume | yes |
| `K` | temperature | no |
| `degC` | temperature | no |
| `degF` | temperature | no |
| `deg` | angle | no |
| `%` | ratio | no |
| `ppm` | ratio | no |
| `%RH` | relative_humidity | no |
| `dB` | level | no |
| `dBm` | power_level | no |
| `one` | dimensionless | no |
| `Sa/s` | sample_rate | yes |
| `V/s` | slew_rate | no |
<!-- GENERATED:units-table:end -->

## Loading a YAML file

Most loaders live in `testerkit.store`:

```python
from pathlib import Path
from testerkit.store import (
    load_project, load_station,
    load_fixture, load_part, load_catalog_entry,
)

project = load_project(Path("testerkit.yaml"))
station = load_station(Path("stations/bench_1.yaml"))
```

The sidecar loader is separate, because the sidecar is keyed by the **test module file** (`tests/test_power.py`), not the YAML file directly. It derives the matching YAML by swapping `.py` → `.yaml`:

```python
from pathlib import Path
from testerkit.execution.sidecar import load_sidecar

sidecar = load_sidecar(Path("tests/test_power.py"))   # reads tests/test_power.yaml
```

Every loader raises with the offending field path on type / shape errors and a clear message on semantic problems (unknown SpecBand `when:` keys, namespace overlap, mutually-exclusive fields). See [models.md](data/models.md) for the full model surface, [api.md](runtime/api.md) for the JSON / MCP entry points.

## See also

- [Models](data/models.md) — every Pydantic model with field tables
- [Catalog schema](catalog/schema.md) — full `InstrumentDefinition` reference
- [Catalog cookbook](catalog/cookbook.md) — recipes per datasheet shape
- [Profiles (how-to)](../how-to/execution/profiles.md) — workflow for the `profiles:` block
- [Limits (how-to)](../how-to/execution/limits.md) — `MeasurementLimitConfig` shapes
- [Spec-driven testing (how-to)](../how-to/execution/spec-driven-testing.md) — characteristic-driven limits
- [Multi-UUT testing (how-to)](../how-to/execution/multi-uut-testing.md) — fixture `sites:` workflow
- [Mock mode (how-to)](../how-to/configuration/mock-mode.md) — station `mock_config:` and sidecar `mocks:`
- [Pytest-native (reference)](overview/pytest-native.md) — node IDs, marker surface
- [TesterKit markers (reference)](pytest/markers.md) — every marker with payload shape
- [Fixtures (concept)](../concepts/configuration/fixtures.md) — design rationale for fixtures
