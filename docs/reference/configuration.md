# Configuration reference

TesterKit uses YAML files for every config surface, validated by Pydantic models. This page enumerates the files, their canonical locations, and the shape of each. Most models reject unknown fields — typos like `descriptin:` fail the load with a clear error pointing at the offending key. (One exception: per-test `mocks:` entries deliberately allow arbitrary keys so they can be forwarded to the underlying mock.) A station, fixture, part or instrument definition has no `id:` key — the file name is the id, and an `id:` line is a load error that names the fix.

For the full field-by-field reference of each model, see [models.md](data/models.md). For deep-dive references on catalog YAML and profile resolution, see the dedicated pages linked from each section.

## YAML files at a glance

<!-- GENERATED:configuration-file-index:start -->
| File | Pydantic model | What it carries |
|---|---|---|
| `testerkit.yaml` | [`ProjectConfig`](data/models.md#projectconfig) | Project root — names, defaults, profiles, multi-site knobs. |
| `stations/<id>.yaml` | [`StationDefinition`](data/models.md#stationdefinition) | Concrete station deployment — instruments, drivers, resources. |
| `fixtures/<id>.yaml` | [`FixtureDefinition`](data/models.md#fixturedefinition) | UUT-pin ↔ instrument-channel routing (single-UUT) or per-site routing (multi-UUT). |
| `parts/<id>.yaml` | [`PartDefinition`](data/models.md#partdefinition) | Part specification — pins, signal groups, characteristics. |
| `sequences/<id>.yaml` | `SequenceConfig` | Ordered steps with defaults for every step — see [Sequence](#sequence--sequencesidyaml). |
| `profiles/<name>.yaml` | [`ProfileConfig`](data/models.md#profileconfig) | One run scenario — phase, sequence, station and fixture choice, per-step overrides. |
| `instruments/<id>.yaml` | [`InstrumentDefinition`](data/models.md#instrumentdefinition) | Instrument capability catalog — see [the instrument definition schema](instruments/schema.md) for the full reference. |
| `assets/<name>.yaml` (instrument) | [`InstrumentAsset`](data/models.md#instrumentasset) | Asset file — one physical instrument's serial and calibration. |
| `assets/<name>.yaml` (station) | [`StationAsset`](data/models.md#stationasset) | Asset file — one physical copy of a station. |
| `assets/<name>.yaml` (fixture) | [`FixtureAsset`](data/models.md#fixtureasset) | Asset file — one physical copy of a fixture. |
<!-- GENERATED:configuration-file-index:end -->

## Project — `testerkit.yaml`

The project root. Lives at the repo root; every other YAML resolves relative to it. Validated by [`ProjectConfig`](data/models.md#projectconfig).

```yaml
# testerkit.yaml
name: my_project                  # required — project name
data_dir: data                    # optional — runs/, events/, channels/ subtree, relative to this file (default: the global per-user data directory, or `$TESTERKIT_HOME/data` when set)
default_station: bench_1          # optional — used when no --station and no hostname match; a name with no file is an error
default_fixture: power_board_fix  # optional — fallback when no --fixture and no profile binds one
default_profile: production       # optional — fallback when no --test-profile
default_sequence: buck            # optional — sequences/<id>.yaml run when no --sequence is given; test paths narrow it (--no-sequence turns it off for one run)
mock_instruments: false           # optional — global mock toggle (CLI: --mock-instruments)

required_inputs:                  # optional — dict[name, PromptConfig] (operator-input prompts)
  operator_id:
    message: "Scan operator badge"
    prompt_type: text

phases:                           # optional — the phases besides development (see Phase requirements)
  production:
    instruments_in_calibration: true

multi_site:                       # optional — multi-UUT orchestrator knobs
  child_grace_seconds: 5.0        # after Ctrl-\\: seconds a site has to disconnect before it is killed

dimensions:                       # optional — the condition names the project uses, for typo warnings (see Names and units)
  supply_ripple: {description: Ripple at the supply pin}
units:                            # optional — extra unit symbols
  krpm: {quantity: frequency}
```

- `required_inputs:` is `dict[str, PromptConfig]`, not a list. Each value is resolved once, before the first step and after the run's launch check, so a run that does not start asks for nothing (when the part under test still has to be chosen, the values are asked around that question, before the check). Each comes from the `--<key>` flag (`operator_id` is `--operator-id`), then the environment variable `TESTERKIT_<KEY>`, then the prompt. A value not given is asked only when the run's phase requires `required_inputs_recorded` (on by default in every phase except `development`); then the run publishes the question and waits for an answer like any prompt; when the prompt's `timeout_seconds` runs out unanswered, the run stops before step 1 with an error naming the flag, the environment variable and the requirement's line. Give the flag or the variable in CI. Without the requirement the input is never asked and never warned about: a value given by flag or environment is still recorded, otherwise it is left out (the `operator_id` column still falls back to the OS login user).
- A prompt offers the last three values answered for that key, newest first: a text or number prompt as an editable dropdown in the operator UI, a hint at the terminal and a `suggestions` list in `testerkit dialogs list` and the `testerkit_dialogs` tool, a choice prompt (part number, revision) with those choices listed first. The operator always picks or types; an empty answer takes no recent value. They are kept per checkout, and never for an input whose name contains `serial`.
- A site worker of a multi-site run never prompts: the values the orchestrator resolved reach it as flags.
- A `required_inputs:` key named like a run column also fills that column: `operator_id` fills the run's `operator_id` and `uut_lot_number` fills `uut_lot_number`. Any other key is saved with the run as an input of the run itself, next to a sequence's params: a number when its `prompt_type` is `number`, with the prompt's `unit`, otherwise text. [Failure diagnosis](../how-to/data/mcp-debug-failures.md) shows it for every unit it compares. A flag or variable that gives something else for a `number` stops the run before step 1. A value given with `--operator` (or the launch page's Operator field) or `--uut-lot-number` wins, and that input is then not asked. A phase that needs a named person lists `operator_id` here, so the operator is always asked.
- A key may not be a value TesterKit records itself: a run column (other than `operator_id` and `uut_lot_number`) or a built-in flag in key form (`uut_serial`, `station`, `test_phase`, …). Such a key fails to load, and the error names the flag and environment variable to use instead, when there is one.
- The run's `operator_id` is the first of these that has a value: `--operator` (or the launch page's Operator field), the `operator_id` required input, then the OS login user. It stays empty only when the login user cannot be read. A multi-site run records the same value in every site: the orchestrator settles it and passes it to each worker as `--operator`.
- Each `default_*` key is a fallback behind an explicit choice; the three differ when nothing is found:
  - `default_station` applies when there is no `--station` and no `hostname:` match. A name with no station file stops the run with an error listing the stations found. With no `default_station`, the project's only station definition is used; several definitions and nothing to choose between them stop the run. See [How one station is chosen](../concepts/configuration/stations.md#how-one-station-is-chosen).
  - `default_fixture` applies when there is no `--fixture` and the active profile names no fixture. A name with no file stops the run with an error. With nothing named, a fixture is chosen only when a selected step needs one: the only fixture that fits the part and the station is used; when several fit, `development` stops with an error listing them and other phases ask the operator (a run with no one to answer gets the same error, except under `CI`, where the run stops with an error naming `TESTERKIT_AUTO_CONFIRM`); when none fits, the run stops with an error naming the step.
  - `default_profile` applies to a bare `pytest` (no `--test-profile`, no `--no-test-profile`) in a project that has profile files. Without it, no profile applies.

### Phase requirements

A phase is a stage in a product's testing, plus the rules a run must meet to count as that stage. `development` is the default and requires nothing. Every other phase (`production`, `validation`, `characterization` are example names) is declared under `phases:`, and an unknown name stops the run with the closest declared one. A run is saved in the phase it asked for, or it does not start.

Each requirement is a yes/no setting under the phase. Write only what you want to change:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
    instruments_in_calibration: true
  characterization:
    verify_limit_configured: false
  golden:
```

| Setting | `development` | other phases |
|---------|---------------|--------------|
| `verify_limit_configured` | off | on |
| `unit_serial_recorded` | off | on |
| `required_inputs_recorded` | off | on |
| `files_committed` | off | on |
| `all_steps_selected` | off | on |
| `fixture_serial_recorded` | off | off |
| `instruments_in_calibration` | off | off |
| `measurements_linked_to_spec` | off | off |
| `bands_covered` | off | off |

| Requirement | Checks | When | If not met |
|-------------|--------|------|------------|
| `unit_serial_recorded` | Each unit's serial is known: reported by the unit's driver, given with `--uut-serial` or `TESTERKIT_UUT_SERIAL`, or typed at a prompt. A serial nobody gave stays empty. | Before step 1 | The run does not start |
| `fixture_serial_recorded` | The serial of a `serialized: true` fixture is known: reported by the fixture's own `driver:` (connected at session start, before the fixture-serial prompt; a serial given as well must match; only a `serialized: true` fixture is read or asked), given with `--fixture-serial` or `TESTERKIT_FIXTURE_SERIAL`, or typed at a prompt. | Before step 1 | The run does not start |
| `required_inputs_recorded` | Every key declared under `required_inputs:` has a value: its flag, its environment variable, or the operator's answer. No effect when `required_inputs:` is empty. | Session start, before step 1 | The run does not start; the error names the flag, the environment variable and this requirement's line |
| `instruments_in_calibration` | Every instrument that is not mocked has a calibration record (an [asset](data/models.md#instrumentasset) due date) that is not past, the date the instrument reports (when it reports one) agrees with the record, and its identity is reported by the instrument or pinned by the role's `serial_number`. A date the instrument reports about itself is never a record. The record is found through the role's `definition:` and serial. The instruments judged are those the run uses (the roles its selected tests take as arguments and its sequence steps name) that are not mocked; an instrument no selected test uses is not judged. In a multi-site run the shared instruments are judged by the orchestrator before any site starts. | After collection, before step 1 — before the run opens | The session stops before the first step and no step runs; the error lists each instrument with its reason |
| `measurements_linked_to_spec` | Every measurement of the step names a `characteristic` or a `uut_pin`. A run with no part selected cannot be checked, so it does not start. | End of each step | That step is `FAILED` |
| `verify_limit_configured` | A `verify` has a limit, or a `name: null` that removes it (see [`verify` with no limit](../how-to/execution/limits.md#verify-with-no-limit--the-phase-decides)). | When the step runs | That step is `ERRORED` |
| `bands_covered` | The station's instruments cover every point the part needs: a point counts as a gap when the part gives every condition the instrument's bands use and no band (or top-level value) covers it. A point that lacks one of those condition names cannot be checked and is a warning. A run with no part selected cannot be checked. | At launch, before anything connects | The run does not start; the error lists each gap |
| `files_committed` | The test files are committed: no file git tracks in the repository differs from the commit, every repository file the run loaded is tracked and is not a link to a file outside the repository, no file is marked for git to ignore its changes (`skip-worktree`, `assume-unchanged`), and the run uses no inline sequence or profile. Untracked files nothing loaded (notes, exports, caches, virtual environments) do not matter. No git means not committed. | At launch, before anything connects | The run does not start |
| `all_steps_selected` | The sequence had no step left out for this launch, by `-k`, `-m`, a test path or `--no-sequence`. A `skip:` written in the sequence or profile is allowed. A project where no sequence would have run is not checked. | At launch, before anything connects | The run does not start; the error names the steps |

Outside `development`, a run with a mock of any kind (`--mock-instruments` or `mock_instruments:`, a station role with `mock: true`, a test's, sequence's or profile's `mocks:`) or with auto-confirm on does not start. No setting changes this.

`development` does not prompt for any identity value: with a serial requirement turned on there and no serial given, the run stops and names the flag and the environment variable.

All problems that can be known at launch are listed together, each with its fix, before anything connects. The complete settings of each phase, defaults included, are saved in the run's `run_config.json`.

Two launch options run a phase's work without saving it in that phase. Both are for one launch: a typed flag or a launch request, never a file or an environment variable.

- `--rehearse` enforces the rules of the run's own phase, mocks and auto-confirm refused, and saves the run as `development`. Run details, the end-of-run line and the run status say `Rehearsal of <phase>, saved as development`.
- `--test-phase development` runs the profile's settings with `development`'s rules, and saves the run there.

The phase keys `require`, `calibration`, `limits`, `traceability`, `guardband_pct` and `tur_min` are a load error. The policy is repo-wide: a profile picks a phase but cannot change its settings.

The start banner names the phase and lists every requirement in force with the `testerkit.yaml` line that turned it on (`built in` for a default), and names any default that is turned off:

```text
testerkit: requires instruments_in_calibration (testerkit.yaml:4)
testerkit: unit_serial_recorded is off for 'production' (phases.production.unit_serial_recorded)
```

Every stop or failure names the requirement, that line, what was found and the fix. When `instruments_in_calibration` is not required, every one of its findings (no calibration record, no identity, a due date that is past, a reported date that disagrees with the record) is a warning instead.

### Session, file, stream and server options

These sections of `testerkit.yaml` are optional, and so is every key in them.

```yaml
# testerkit.yaml (under session:)
idle_lease_seconds: 1800   # a script may pause up to 30 minutes between readings
```

| Key | Default | Meaning |
|---|---|---|
| `session.idle_lease_seconds` | `900` | A session that records nothing for this many seconds is treated as abandoned. Less than `900` is a load error, because a session must outlast its runs. |
| `session.abandon_grace_seconds` | `300` | Seconds to wait after that before the session is closed. A new event in this time keeps it open. |
| `session.abandon_reason` | `abandoned` | The reason recorded on a session closed this way. |
| `files.backend` | `files/` in the data directory | Where captured files (images, vendor files) are stored: a root URI such as `s3://bucket/path`. `TESTERKIT_FILES_BACKEND` wins over it. |
| `files.frame_push_max_rows`, `files.frame_push_max_wait`, `files.frame_push_queue_max` | `256`, `0.05`, `1024` | Live view of a streamed file: frames per batch, seconds to wait for a batch, and frames held before the oldest are dropped from the live view. |
| `stream.checkpoint_cadence` | a third of `session.idle_lease_seconds` | Seconds between the events that show a long stream is still alive. Must be shorter than `session.idle_lease_seconds`. |
| `server.url` | none | The TesterKit server that `testerkit connect` and `testerkit forward` use. `--url` and `TESTERKIT_SERVER_URL` win over it. The login token is never stored in the project. |

## Station — `stations/<id>.yaml`

Concrete station deployment. Validated by [`StationDefinition`](data/models.md#stationdefinition). The file name is the station's id.

```yaml
# stations/bench_1.yaml
name: "Bench 1"                   # optional — display name (default: the file name)
base: bench_01                    # optional — another station definition this one builds on
hostname: bench-01.lab            # optional — auto-matches socket.gethostname() at session start
location: "Lab 3, Rack B"
timezone: America/Denver          # optional — IANA zone of the site; new runs take their UTC offset from it instead of the machine's clock (see Operator UI → Measurements, station days)
description: "RF + thermal characterization bench"

instruments:                      # dict[role, StationInstrumentConfig]; the key is the role name
  dmm:
    type: dmm                     # what kind of instrument fills the role; required unless `definition:` gives it
    driver: drivers.dmm.DMM         # your own driver class: drivers/dmm.py in the project
    resource_name: "TCPIP0::192.168.1.50::INSTR"   # passed to the driver class as its first argument
    definition: keysight_34461a   # optional — catalog entry for this instrument model
    serial_number: "MY12345678"   # optional — the unit this role is meant to hold (checked against the serial the driver reports; a mismatch stops the run)
    mock: false                   # true = substitute a mock returning mock_config values for the real driver
    mock_config:                  # keys are driver METHOD NAMES (not signal names)
      measure_dc_voltage: 3.31
      measure_current: 0.105
    description: "Lab calibrated 2026-04-12"

  psu:
    type: psu
    driver: drivers.psu.PSU
    resource_name: "USB0::0x1AB1::0x0E11::DP8B240500001::INSTR"
```

- A station definition with no `hostname:`, no `location:`, and no `resource_name:` or `serial_number:` on any role, which another station names in `base:` and which no station asset names, is a template. A template is never the "only station definition" and is left out of the list of stations in the several-definitions error. A definition with any of those facts stays selectable when another station builds on it.
- `base:` merges roles by name: a role the variant writes replaces the inherited one whole, a new name adds one, `<role>: null` removes one. See [Stations](../concepts/configuration/stations.md#a-station-design-built-on-another) and [Configuring stations](../how-to/configuration/configuring-stations.md#variants-with-base).
- `mock_config` keys are driver method names (`measure_dc_voltage`, `set_voltage`), not signal names. See [how-to/mock-mode.md](../how-to/configuration/mock-mode.md).
- `type:` loads with any string; the known values are the [`InstrumentType`](data/models.md#instrumenttype) list.
- Check: real-hardware instruments (`mock: false`) require at least one of `resource_name:`, `driver:`, `definition:` or `serial_number:`. Mock-only instruments don't.
- A channel is named by a fixture connection's `instrument_channel`, not on the station.

## Fixture — `fixtures/<id>.yaml`

UUT-pin ↔ instrument-channel routing. Validated by [`FixtureDefinition`](data/models.md#fixturedefinition).

Single-UUT — top-level `connections:`:

```yaml
# fixtures/power_board_fixture.yaml
name: "Power Board Test Fixture"
parts: [power_board]                   # parts this fixture accepts; every uut_pin must exist on each (omit = any part)
stations: [bench_01, bench_hv]         # station definitions this fixture accepts (a variant passes when its base is listed; omit = any)
uut_resource_name: "/dev/ttyUSB0"      # optional — UUT control connection
description: "Standard 4-rail board fixture"

connections:                           # dict[name, FixtureConnection]; the key is the connection's name
  vout_measure:
    instrument_role: dmm               # role name on the station
    instrument_channel: "1"
    instrument_terminal: hi            # optional — hi / lo / sense_hi / sense_lo / signal / …
    uut_pin: VOUT                      # reference into PartDefinition.pins
    net: VOUT_3V3                      # optional — schematic net name
    function: dc_voltage               # optional — tells two connections on one pin apart (DMM for DC, scope for AC)
    description: "Direct-wired DMM probe on VOUT"

  vout_switched:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: VOUT
    function: ac_voltage
    route:                             # optional — switch routing (SwitchRoute)
      switch_role: matrix              # role name of the switch instrument
      channels: ["r0c0"]
      settling_ms: 10
```

Multi-UUT — shared `connections:` once, `sites:` state only what differs:

```yaml
# fixtures/power_board_fixture.yaml
name: "Quad Power Board Fixture"
parts: [power_board]
stations: [bench_4ch]
uut_resource_name: "/dev/ttyUSB0"      # default for every site
connections:                           # the first site's wiring
  vout_measure:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: VOUT
sites:                                 # list[FixtureSite] (ordered; index = position)
  - name: left                         # optional human label
    description: "Bottom-left site"
  - name: right
    uut_resource_name: "/dev/ttyUSB1"  # overrides the fixture's
    connections:
      vout_measure:
        instrument_channel: "2"        # only the fields that differ
```

- A connection's name is its dict key; an inner `name:` is a load error. The retired keys `part_id`, `part_family`, `part_revision`, `uut_resource`, a connection's `instrument:` and a route's `switch:` are load errors that name their replacement.
- Two connections on one pin need distinct `function:` values; the same pin and function twice in one site is a load error naming both. A lookup that meets more than one candidate is an error naming them; entry order never decides.
- `sites:` is an ordered list; each site's 0-based position is its `site_index` (never authored in YAML). The `name:` on a site is optional.
- A site's connection entry changes only the fields it names. A key that is not in the shared `connections:` adds a site-only connection and must be complete: `uut_pin` or `net`, plus `instrument_role`. A site's `uut_resource_name` falls back to the fixture's.
- `base:` builds a fixture on another: connections and instruments merge by name (`<name>: null` removes one); any other key the variant states replaces the base's.

See [concepts/fixtures.md](../concepts/configuration/fixtures.md) for the design rationale, [how-to/multi-uut-testing.md](../how-to/execution/multi-uut-testing.md) for site workflow.

## Part — `parts/<id>.yaml`

Part specification. Validated by [`PartDefinition`](data/models.md#partdefinition). The file name is the part's id.

```yaml
# parts/power_board.yaml
name: "DC-DC Power Board"             # optional — display name (default: the file name)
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
- `bands:` entries may overlap only when one lies wholly inside the other (two identical rows are a load error); the innermost band holds. A `when:` bound is `{low, high, comparator, unit}` (default comparator `GELE`, both ends included), a single value, or a list of values, and its name is a project dimension, or any name you write (see [Names and units](#names-and-units)).
- `pins:` entries take `designator`, `net`, `type` and `description`. A characteristic entry takes no `name:`: the entry's key is its name.
- `base:` lets a part inherit from another. The loader finds the base by file name anywhere under `parts/`; the same name in two files is a load error naming both. `pins`, `signal_groups` and `characteristics` merge by name (the variant's entry replaces the inherited one whole; `name: null` removes it); every other key the variant states replaces the base's, and keys it leaves out are inherited. Circular and missing-base references raise an error at load time.
- The part for a run is chosen by `--uut-part-number` or `TESTERKIT_UUT_PART_NUMBER` (matched against `part_number:`; a number no file claims is an error), else the project's only part file. With several part files and no number given, the run stops with an error listing the part numbers, or the operator is asked at session start when a prompt is allowed.

See [tutorial/06-specifications.md](../tutorial/06-specifications.md) for the workflow and [how-to/spec-driven-testing.md](../how-to/execution/spec-driven-testing.md) for spec-driven verify.

## Sequence — `sequences/<id>.yaml`

Three ordered lists of steps (`setup:`, `main:` and `cleanup:`), plus defaults for every step. A step is a test with its own limits, params and sweeps, an action (code that does something and is not meant to judge), a prompt that asks the operator, or a call of another sequence. The file name is the id; an `id:` key is a load error. The top level and each kind of step (`test:`, `action:`, `prompt:`, `sequence:`) are validated separately; all reject unknown keys. For writing and running one, see [How-to → Sequences](../how-to/execution/sequences.md); for how the layers combine, see [Concepts → Sequences](../concepts/execution/sequences.md).

```yaml
# sequences/buck.yaml
description: Buck converter rail checks   # optional free text
roles: [dmm, psu, psu_aux]            # optional — the station roles this sequence uses
reserve: [psu]                        # optional — keep these for every step (see the table)
params:                               # the sequence's interface: names and defaults
  vin_max: 5.5
  v_min: 3.28
  temp: 25                            # a loop key must be declared here

sweeps:                               # loops the WHOLE sequence, one pass per row
  - {temp: [25, 85]}                  # keys must be declared under params:

limits:                               # dict[measurement_name, limit | null]
  v_rail: {low: 3.2, high: 3.4, unit: V}

retry: {max_retries: 1, delay: 0.5}   # retry settings
prompts: {}                           # dict[name, PromptConfig | null]
mocks: []                             # list of mock entries

setup:                                # optional; runs before main:
  - name: power_on
    action: tests/test_bench.py::power_on   # an action: code that does something, no limits:

main:
  - name: connect_uut
    prompt: "Connect the UUT, then press Continue."
  - name: rail_high_line              # required; letters, digits, underscores; unique
    test: tests/test_rail.py::test_rail   # required; path.py::function, path.py::Class::method or package.module::function
    description: Rail at high line    # shown by `testerkit sequence show`
    params: {vin: {param: vin_max}}   # constants for the test's own arguments
    sweeps:                           # list[SweepEntry]; first layer is the outermost loop
      - {load: {linear: {start: 0, stop: 1, count: 5}}}
    limits:
      v_rail: {low: {param: v_min}, high: 3.32, unit: V}   # {param: name} reads the sequence's params
    mocks:
      - {target: dmm.measure_dc_voltage, return_value: 3.31}
    retry:
      max_retries: 2                  # not "max_attempts"
      delay: 1.0                      # seconds; not "delay_seconds"
      when: errored                   # failed | errored; omitted = retry both
    prompts:
      confirm_uut_seated:
        message: "Confirm UUT is seated correctly"
        prompt_type: confirm
    auto_answers: {confirm_uut_seated: true}   # CI stand-in for the test's prompt
    characteristics: [rail_3v3_output]    # bind the test to part characteristics
    connections: [vout_measure]           # constrain to a subset of fixture connections
    roles: {psu: psu_aux}                 # this step's `psu` is the station's `psu_aux`
    requires: [connect_uut]               # skipped unless connect_uut passed
    on_fail: stop                         # nothing after this step starts if it fails

cleanup:                              # optional; every step runs, whatever happened before
  - name: power_off
    action: tests/test_bench.py::power_off
```

The other kinds of step, in one file:

```yaml
# sequences/buck.yaml
steps:
  - name: connect_uut                     # a prompt step: asks the operator, runs no test
    prompt: "Connect the UUT, then press Continue."
  - name: chamber_temp
    prompt:
      message: "Enter the chamber temperature."
      prompt_type: number
      unit: degC
      limit: {low: 20, high: 30}          # judges the answer
    auto_answer: 25                       # CI stand-in
  - name: rail_checks                     # a call step: runs sequences/rail.yaml as one group
    sequence: rail
    params: {vin_max: 5.0}                # a param the callee declares
    on_fail: continue
```

Top-level keys of a sequence file:

| Key | Meaning |
|---|---|
| `description` | Free text shown where the sequence is viewed. |
| `roles` | The station roles the sequence uses. Each must be a role of the active station, or the load fails. When listed, the targets of a step's `roles:` and the values of a call's `roles:` must be among them. |
| `reserve` | The station roles the sequence keeps for all its steps, from before its first step until after its last: for a launched sequence the whole run, for a called one each pass of the call. Nothing is added automatically. Each name must be a role of the active station, and when `roles:` is listed, one of them; a call's `roles:` maps the names the same way as for its steps. A role that no step of the run uses is not connected, so it reserves nothing. See [Multi-UUT testing](../how-to/execution/multi-uut-testing.md#sharing-one-instrument-across-sites). |
| `params` | The sequence's interface: names with default values. A step receives one only through `{param: name}`. |
| `sweeps` | Loops the whole sequence, one pass per row. Every key must be declared under `params:`. |
| `limits`, `prompts` | Defaults for every step; merge by name with the step's own. |
| `retry`, `mocks` | Defaults for every step; a step that states the field replaces the default whole. |
| `auto_answers` | Stand-in answers for CI, a default for every test step and prompt step; a step's own value wins. A call step cannot set it, and the calling sequence's `auto_answers` do not reach inside the called sequence. A key is a prompt step's name or the name of a prompt a test step asks; a key that names neither is a load error. |
| `on_fail` | `continue` (default) or `stop`: what follows a step that fails (a missed limit or a failed `assert`). The default for every step inside it. A step's own value wins. |
| `on_error` | `stop` (default) or `continue`: what follows a step that errors (any other exception, a fixture error, an empty reading). The default for every step inside it. A step's own value wins. |
| `timeout_seconds` | The time limit for every test and action step inside it, in seconds. No limit when left out. A step's own value wins. |
| `marks` | pytest marks for every step; see [Other pytest marks](#other-pytest-marks). |
| `setup` | Steps that run before `main:`. A failed setup step skips the setup steps after it and every step in `main:`; `cleanup:` still runs. |
| `main`, `steps` | The ordered list of steps. The two words mean the same: write `steps:` when it is the only list, and `main:` beside `setup:` or `cleanup:`. A file with both is a load error. Run data calls the list `main`. |
| `cleanup` | Steps that run after `main:`. Every cleanup step is attempted, whatever the others did and in every way a run ends (a first stop included). `on_fail: stop`, `on_error: stop`, `requires:` and `{output: ...}` on a cleanup step are load errors. |

`on_fail`, `on_error` and `timeout_seconds` written as `null` cancel what would be inherited, so the built-in behaviour applies: `continue`, `stop` and no limit. It works on a step, over the top of the sequence or profile; at the top of a profile, over the top of the sequence (a step's own value still wins); and in a profile's `steps:` entry, over the step's own value. A key left out inherits.

A step name is unique across `setup`, `main` and `cleanup`. A call, a sweep, `-k` and a profile's `steps:` treat the three lists as one ordered list; a step in `main:` may `requires:` a setup step, and none may require a cleanup step. See [How-to → Set up and clean up](../how-to/execution/sequences.md#set-up-and-clean-up).

Keys of a test step (a step with `test:`):

| Key | Meaning |
|---|---|
| `name` | Required. Letters, digits and underscores, starting with a letter or underscore; unique in the sequence. |
| `test` | Required. `path/to/file.py::function`, `path/to/file.py::TestClass::method` or `package.module::function`. |
| `requires` | Names of earlier steps of this sequence that must have passed (or ended `DONE`, with no verdict), or the step is skipped. A name that is no step, a later step or a cycle is a load error. |
| `on_fail` | `continue` or `stop`. `stop` ends the run when the step fails after its retries. Unset: the profile's top-level `on_fail`, then the sequence's, else `continue`. |
| `on_error` | `continue` or `stop`. `stop` ends the run when the step errors after its retries. Unset: the profile's top-level `on_error`, then the sequence's, else `stop`. |
| `timeout_seconds` | A number above 0. A test body that runs longer is interrupted and the step is ERRORED; `on_error` decides what follows. It times one attempt at one vector: fixture setup and teardown and the wait for a shared instrument do not count, and the clock stops while a prompt waits for a person. While a debugger is attached there is no limit, so you can pause at a breakpoint for as long as you like; a step that hangs then needs a Stop. Unset: the profile's top-level value, then the sequence's, else no limit. |
| `skip` | `true`, or a reason (`skip: "no load fitted"`): the step is recorded as SKIPPED with the reason `skipped by sequence <id>[: <reason>]`, and no fixture of its own sets up. A profile can override it (`skip: false` runs it). A step that `requires:` a skipped step is skipped too. Call steps and prompt steps take `skip` too; a skipped call skips every step in it. |
| `auto_answers` | `{prompt name: answer}`: the stand-in answers `--auto-confirm` gives the test's prompts. A value may be `{param: name}`, where `name` is one of the step's own `params:` or sweep keys (pass a sequence param on with `params: {name: {param: name}}`). A name that is no prompt of the step is a load error. |
| `description` | Free text, shown by `testerkit sequence show`. |
| `params` | Constants for the test's own non-fixture arguments. A value may be `{param: name}`. A name may also be a key in the step's `sweeps:`. |
| `sweeps` | List of layers. Keys in one layer step together; layers multiply; a key in two layers is a load error. A value is a list, `{param: name}`, or a generator: `linear` (`start`, `stop`, and `step` or `count`), `logarithmic` (`start`, `stop`, `count`; real values, both above 0), `repeat` (`value`, `count`). |
| `limits` | See [the limit entry model](data/models.md#measurementlimitconfig). Supports direct `{low, high, nominal, unit}`, characteristic-driven `{characteristic, tolerance_pct}`, conditional `{bands: [...]}`, and `callable:`, each with an optional `guardband_pct` — see [how-to/limits.md](../how-to/execution/limits.md). `name: null` records the value without judging it, whether or not a weaker layer has a limit for the name. In a sequence, `{param: name}` is accepted in `low`, `high`, `nominal` and `characteristic:` (also inside `bands:`) and is a load error in any other limit field. |
| `mocks` | List of mock entries: `target:` plus the keyword arguments of `unittest.mock.patch.object`. |
| `retry` | `max_retries`, `delay`, `when` (`failed` or `errored`; left out, both are retried); see [markers](pytest/markers.md#testerkit_retry). |
| `prompts` | `dict[name, PromptConfig]`. `name: null` removes an inherited prompt. |
| `characteristics` | List of part characteristic ids the test binds to. |
| `connections` | A list of fixture-connection names, or a mapping of instrument to channels. |
| `roles` | `{role_the_test_uses: station_role}`. The target must be a role of the active station. |
| `marks` | pytest marks for the step; see [Other pytest marks](#other-pytest-marks). |

Keys of an action step (a step with `action:`): the same as a test step, with `action` in place of `test` and no `limits`. `limits:` on an action is a load error; the action inherits the sequence's `limits`. It records `step_type` `action`. See [How-to → `action:`](../how-to/execution/sequences.md#action-is-a-step-that-does-not-judge).

Keys of a prompt step (a step with `prompt:`):

| Key | Meaning |
|---|---|
| `name` | Required; as for a test step. |
| `prompt` | Required. A message string (a confirm prompt) or a [`PromptConfig`](data/models.md#promptconfig): `message`, `prompt_type` (`confirm`, `choice`, `text` or `number`), `choices`, `timeout_seconds`, `unit` and `limit`. A `limit:` judges the answer: a number against `low` / `high`; a text or choice answer with a text `nominal` and `comparator: EQ` (the default) or `NE` (one of `choices`). A confirm prompt takes no `limit:`. |
| `params`, `sweeps` | Values that fill `{name}` placeholders in the message. A prompt with `sweeps:` asks once per vector. |
| `requires`, `on_fail`, `on_error`, `description` | As for a test step. There is no `timeout_seconds` on the step: set it inside `prompt:`. |
| `skip` | As for a test step: `true` or a reason; the prompt is not asked and the step is recorded as SKIPPED. |
| `level` | `run` records the answer on the run instead of the step. |
| `auto_answer` | The one stand-in answer `--auto-confirm` gives. A number prompt needs a number, a choice prompt one of its `choices`; a value may be `{param: name}`. With the switch on, a prompt step with no stand-in is a load error (a confirm needs none). |

Keys of a call step (a step with `sequence:`):

| Key | Meaning |
|---|---|
| `name` | Required; as for a test step. |
| `sequence` | Required. The id of a sequence file in the same `sequences/` folder. |
| `description`, `requires` | As for a test step. |
| `skip` | As for a test step: `true` or a reason. The call and every step in it are recorded as SKIPPED, with the reason naming the sequence file that wrote it. |
| `params`, `sweeps` | Must name params the callee declares. A call's `params:` are recorded as inputs on the call's group row. |
| `roles` | `{callee_role: caller_role}`. When the callee lists `roles:`, the key must be one of them; when the calling sequence lists `roles:`, the value must be one of them. |
| `on_fail` | `continue` or `stop`, like any step. It acts on the call's result: `stop` ends the calling sequence when the call ends failed; `continue` (the default) carries on. Inside the call only the callee's own steps and its top-level `on_fail` decide; a `stop` there ends the call, which returns failed. The calling sequence's top-level `on_fail` is the default of its own steps, call steps included, and never reaches inside the callee. `propagate` is a load error. |
| `on_error` | `continue` or `stop` (the default), acting in the same way when the call ends errored. A call step takes no `timeout_seconds`. |

Any other key (`limits`, `retry`, `prompts`, `mocks`, `characteristics`, `connections`, `marks`, `auto_answers`) is a load error: "a call step cannot set `<key>:`". The called sequence sets its own, and the call passes values through its `params:`. How a call combines its fields with the callee's is in [How-to → Sequences](../how-to/execution/sequences.md#call-another-sequence).

A step or sequence that states `id`, `gate`, `expect`, `confirm`, `aliases` or `runner` fails to load with an error that names the key and the key to use: `name:` for `id`, `roles:` for `aliases`, `marks:` for `runner`, a `prompt:` step for `gate` and `confirm`, `limit:` for `expect`.

### Selecting a sequence

`pytest --sequence <id>` runs `sequences/<id>.yaml`; the argument is an id, not a path. With neither flag, the active profile's `sequence:` selects the sequence; `--sequence <other>` and `--no-sequence` both conflict with it and stop the run with an error. A step id (`sequences/<id>.yaml::<step>`) or a sequence file (`sequences/<id>.yaml`) on the command line selects its own sequence, and conflicts with another one named by the flag or the profile. Otherwise `default_sequence: <id>` in `testerkit.yaml` selects the sequence. `pytest --no-sequence` ignores `default_sequence` for one run, and so does a selected profile with `steps:` and no `sequence:` (it sets steps for the plain pytest run; with `--sequence` as well, the run stops with an error naming both). With neither, the run is a bare pytest run. Test paths, step ids, `-k` and `-m` narrow the sequence to the steps they match; the steps left out are recorded as skipped. Test paths that match no step of `default_sequence` stop the run with an error.

```yaml
# testerkit.yaml (under default_sequence:)
default_sequence: buck
```

### How a step's fields combine

Lowest first: the test's own markers, the sequence's top-level values, the step, the active profile's `steps:` entry for the step. The profile's entry follows the same rules as the step.

| Field | Combination |
|---|---|
| `limits`, `prompts`, `params` | Merge by name. A repeated name replaces the entry whole; `name: null` removes it (under `prompts` and `params` there must be one to remove). |
| `sweeps`, `mocks`, `retry`, `characteristics`, `connections`, `roles` | A step that states the field uses its own value and replaces the test's own marker for it whole. The sequence's top-level `mocks` and `retry` act the same way for every step. When neither states the field, the test's own marker stays in force. |

The sequence's `sweeps:` and `params:` are not defaults for steps; see the table above.

CLI flags compose with these layers rather than overriding them wholesale. For example `--mock-instruments` overrides `ProjectConfig.mock_instruments`; `-k` / `-m` narrow the tests of the run.

### Other pytest marks

`marks:` on a step or at the top of the sequence attaches pytest marks that have no key of their own, such as `flaky` from `pytest-rerunfailures`. It is a list of single-key mappings; the key is the mark name and the value is its argument.

```yaml
# sequences/buck.yaml
marks:
  - flaky: {reruns: 2}      # every step

steps:
  - name: soak
    test: tests/test_rail.py::test_soak
    marks:
      - flaky: {reruns: 5}  # replaces the sequence's marks for this step
```

A step that states `marks:` replaces the sequence's `marks:` whole. Four entries are load errors:

| Entry | Error points to |
|---|---|
| `testerkit_<name>` (any TesterKit mark) | the real key: `<name>:` |
| `skip` | `skip:` |
| `parametrize` | `sweeps:` |
| `usefixtures` | put `@pytest.mark.usefixtures(...)` on the test, or use an autouse fixture in `conftest.py` |

In a bare pytest run (no sequence), the inline `@pytest.mark.<name>(...)` decorators on the test's class and method apply, then the `steps:` entries of the active profile (a profile with `steps:` and no `sequence:`) injected as markers at collection time. See [Markers → Where markers live](pytest/markers.md#where-markers-live).

See [pytest-native.md](overview/pytest-native.md) for pytest node IDs and [reference/markers.md](pytest/markers.md) for the full marker surface.

## Profile files — `profiles/<name>.yaml`

A profile is a [`ProfileConfig`](data/models.md#profileconfig): one file per run scenario, named by its file stem. Selected at session start with `--test-profile <name>` or `default_profile`. A `profiles:` or `runner:` key in `testerkit.yaml` is a load error.

```yaml
# profiles/production.yaml
description: "Production line"
test_phase: production                 # the run's phase
sequence: buck                         # the sequence this profile runs
params: {vin: 12}                      # the sequence's parameters (needs sequence)
roles: {supply: psu1}                  # sequence role -> station role (needs sequence)
stations: [bench_1]                    # station definitions this profile accepts; the selected station, or one it builds on with `base:`, must be listed
fixture: buck_3v3_bench                # bind a fixture (--fixture wins)
mock_instruments: false                # mocks on or off for this profile
auto_confirm: false                    # answer prompts with their stand-ins
on_fail: stop                          # default for a step with no on_fail of its own
on_error: stop                         # the same for on_error
timeout_seconds: 60                    # the same for timeout_seconds
steps:                                 # overrides keyed by step path
  rail:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
  lid: {skip: true}
```

Each `steps:` entry takes the same fields as the sequence step it names. `skip: true` or `skip: "<reason>"` skips the step (recorded as `skipped by profile <name>[: <reason>]`); `skip: false` runs a step the sequence skips. The profile is the last layer: code < sequence < step < profile. A key that names no step of the sequence is an error. A step that `requires:` a skipped step is skipped too; a step un-skipped inside a skipped call does not run. See [how-to/profiles.md](../how-to/execution/profiles.md) for the workflow.

## Instrument definition — `instruments/<id>.yaml`

Instrument capability catalog. Validated by [`InstrumentDefinition`](data/models.md#instrumentdefinition). Full reference: [the instrument definition schema](instruments/schema.md); worked recipes: [the cookbook](instruments/cookbook.md).

In brief, fields sit at the root:

```yaml
# instruments/keysight_34465a.yaml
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

Variant SKUs use a separate file with `base:` pointing at the parent — the loader merges `channels` and `attributes` by name; a variant that states `capabilities` replaces the base's list whole, so it restates every capability. See [Variants](instruments/schema.md#variants-option-codes).

## Names and units

The shipped list of units (what a `unit:` may be). Condition names (the `when:` keys) are free: a part's `when:` and a test's param or sweep must use the same name, which is matched exactly. A `when:` bound's `unit:` says what its own numbers are written in; bounds of one name written in `mV` and `V` compare in the base unit of their quantity.

A project adds units under `units:` in `testerkit.yaml`, and may list the condition names it uses under `dimensions:`:

```yaml
# testerkit.yaml (under units:)
units:
  krpm: {quantity: frequency}                # symbol: its quantity (a quantity in the units table below)
dimensions:
  supply_ripple: {description: Ripple at the supply pin}
  fan_speed:                                 # a name needs no description
```

- `dimensions:` is optional; each entry is a name with an optional `description:`. It drives typo warnings: a `when:` name close to a declared name, and not one itself, warns. A project that lists no names is never warned.
- A project unit takes no SI prefixes (`si_prefix` is an error), and a symbol that already reads as a prefix on a shipped unit (`kV`) is an error.
- One `when:` name written in units of two quantities (`V` and `A`), or of units that do not convert (`degC` and `K`), fails at load.
- `dimensions:` and `units:` are read from the `testerkit.yaml` of the project that holds the file being loaded, or of the pytest root during a run, so they apply when `pytest` starts in a subfolder.
- Units written with SI prefixes (`mV`, `kohm`) convert between each other; nothing else converts.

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
| `lx` | illuminance | yes |
| `dB` | level | no |
| `dBm` | power_level | no |
| `one` | dimensionless | no |
| `Sa/s` | sample_rate | yes |
| `V/s` | slew_rate | no |
<!-- GENERATED:units-table:end -->

## Values that are refused

A value that can never be right is refused with one message, which names the file, the field, what is wrong and what to write. `testerkit validate` reports it, a run that loads the file stops before its first step, a save over HTTP or MCP writes nothing, and the editors do not take it when it is typed.

| Refused | Where |
|---|---|
| A range whose `low:` is above its `high:` (equal ends are allowed) | `range:` of a signal, condition, control, attribute or band, and a band's `when:`, in instrument and part definitions |
| A negative accuracy (`pct_reading`, `pct_range`, `absolute`) or resolution (`bits`, `digits`, `value`) | instrument and part definitions |
| A negative `sigma:` of a simulated reading | `mock_config:` of a station or fixture role |
| `cal_due:` before `cal_last:` | instrument and fixture assets |
| A switch route with no channel, one channel twice, or a negative `settling_ms:` | fixture connections |
| A route channel the switch does not have, or an instrument channel or terminal the instrument does not have | fixture connections, when the role's instrument definition lists its `channels:` (or the channel its `terminals:`) |
| A unit of another quantity, such as `ac_voltage` in `A` | instrument definitions: the `voltage` of `dc_voltage` and `ac_voltage`, the `current` of `dc_current` and `ac_current`, the `resistance` of `resistance`, and the capability's `unit:`. A prefix such as `mV` is fine, and `ac_voltage` may be in `Vpp`, `dBm` or `dB` |

An editor opens a file that already holds such a value, shows the field and the message, and lets you change it. It can be saved once every file you changed loads.

Limits in tests, sequences and profiles are not checked by these rules.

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

Every loader raises with the offending field path on type / shape errors and a clear message on semantic problems (overlapping `bands:`, overlapping names, mutually-exclusive fields). See [models.md](data/models.md) for the full model surface, [api.md](runtime/api.md) for the JSON / MCP entry points.

## See also

- [Models](data/models.md) — every Pydantic model with field tables
- [Instrument definition schema](instruments/schema.md) — full `InstrumentDefinition` reference
- [Instrument definition cookbook](instruments/cookbook.md) — recipes per datasheet shape
- [Sequences (how-to)](../how-to/execution/sequences.md) — write, run and narrow a sequence
- [Sequences (concepts)](../concepts/execution/sequences.md) — how a step's configuration is layered
- [Profiles (how-to)](../how-to/execution/profiles.md) — workflow for the `profiles:` block
- [Limits (how-to)](../how-to/execution/limits.md) — limit entry shapes
- [Spec-driven testing (how-to)](../how-to/execution/spec-driven-testing.md) — characteristic-driven limits
- [Multi-UUT testing (how-to)](../how-to/execution/multi-uut-testing.md) — fixture `sites:` workflow
- [Mock mode (how-to)](../how-to/configuration/mock-mode.md) — station `mock_config:` and sequence `mocks:`
- [Pytest-native (reference)](overview/pytest-native.md) — node IDs, marker surface
- [TesterKit markers (reference)](pytest/markers.md) — every marker with payload shape
- [Fixtures (concept)](../concepts/configuration/fixtures.md) — design rationale for fixtures
