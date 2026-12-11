# Stations

```yaml
# stations/bench_01.yaml
name: Bench 01
location: Lab A
instruments:
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
    definition: keysight_e36312a
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
    definition: keysight_34461a
    serial_number: "MY12345678"
```

A **station** is the bench: the instruments one test setup has and how to reach them. It is a **station definition** — one YAML file in `stations/`. The file name is the station's id (`bench_01`); the file has no `id:` key. `name:` is an optional label that defaults to the id. Each key under `instruments:` is a **role**. A role is the name your tests use for an instrument (`psu`, `dmm`); TesterKit registers a pytest fixture with that name. [Tutorial step 7](../../tutorial/07-real-instruments.md) writes one.

TesterKit ships no instrument drivers. `driver:` points at a class you bring (PyMeasure, PyVISA, a vendor library, your own).

## What a role entry says

| Key | Meaning |
|---|---|
| `type` | What kind of instrument fills the role: `dmm`, `psu`, `electronic_load`, `oscilloscope`, `smu`, and so on. A role needs `type`, or a `definition` that gives one. The file loads with any string; the known values are the [`InstrumentType`](../../reference/data/models.md#instrumenttype) list. |
| `driver` | Dotted import path of your driver class. |
| `resource_name` | VISA address, COM port or other connection string. TesterKit passes it to the driver class as its first argument. |
| `definition` | The id of an instrument definition in the project's `instruments/` folder. A name with no such file fails the load. The definition lists what the model can measure or source; capability matching reads it. See [Capabilities](capabilities.md). |
| `serial_number` | Optional. The serial number of the unit this role must find, written as quoted text. A real role compares it with the serial the instrument reports the first time a test uses the role (the same check covers the definition's `model`); a difference stops the run with a message naming the role, what was expected and what was found. |
| `mock`, `mock_config` | Run this role as a stand-in, and the canned values it returns. See [Mock mode](../../how-to/configuration/mock-mode.md). |
| `description` | Free text. |

A real-hardware role needs at least one of `resource_name`, `driver`, `definition` or `serial_number`. A role with `mock: true` needs none.

`type` and `definition` answer different questions. `type` says what the role is (any DMM). `definition` says which model sits there (a 34461A), so the catalog can say what it measures and to what accuracy.

The full key list with types is in the [station reference](../../reference/configuration.md#station--stationsidyaml) and the [`StationDefinition`](../../reference/data/models.md#stationdefinition) model. A key that is not in that list fails the load, naming the key.

## Definition and asset

A **definition** is a design: what a kind of thing is. An **asset** is one physical copy of it. Assets live in `assets/`, and a file is one of three kinds by which key it has: `instrument:`, `station:` or `fixture:`, naming the definition it is a copy of.

| | Definition | Asset |
|---|---|---|
| Instrument | `instruments/keysight_34461a.yaml`: manufacturer, model, capabilities | `assets/<any name>.yaml` with `instrument: keysight_34461a`: this unit's `serial_number` and calibration |
| Station | `stations/bench_01.yaml`: roles, drivers, definitions | `station: bench_01` with this bench's `serial_number`, `hostname`, `location` and per-role `resource_name` / `serial_number` |
| Fixture | `fixtures/buck_3v3_bench.yaml`: wiring | `fixture: buck_3v3_bench` with this copy's `serial_number`, `uut_resource_name` and per-site values |

An asset is its definition plus its `serial_number`, which is text and so is quoted in YAML. The file name is free. The definition holds what every copy shares and the asset only what differs between copies, so a second bench of the same design is a station asset, not a second station file. Asset fields and examples: [Configuring stations](../../how-to/configuration/configuring-stations.md#instrument-assets).

TesterKit matches an instrument asset at connect, by the role's definition and the serial the driver reports (or the role's `serial_number` pin), never by the role name or the reported model. Serials compare exactly as written, apart from surrounding spaces. A run records, per instrument, where its identity and calibration came from: `reported` (the driver), `config` or `none`. For identity, `config` means the role's `serial_number` pin; for calibration, it means an asset record supplied the date. A mocked role never looks up an asset. [Mock mode](../../how-to/configuration/mock-mode.md#how-it-works) shows what a mocked run reads.

### Where an instrument belongs

Declare a role in one of two places, by what happens to the instrument when the fixture is swapped:

- **It stays on the bench: the station's `instruments:`.** The bench's DMM and PSU stay where they are when you change fixtures.
- **It leaves with the fixture: the fixture's `instruments:`.** A programmable load board or an ID reader built into one fixture goes where that fixture goes. See [Fixtures: serialized and active fixtures](fixtures.md#serialized-and-active-fixtures).

Station roles and fixture roles share one set of names, because a test names a role as a pytest fixture and a connection's `instrument_role` names it too. A role name on both the station and the chosen fixture is a load error naming both files.

## A station design built on another

`base:` builds a station design on top of another one:

```yaml
# stations/bench_hv.yaml
name: Bench HV
base: bench_01
instruments:
  hv_psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::7::INSTR"
```

`bench_hv` inherits everything `bench_01` states and changes only what it writes. A role with the same name replaces the inherited role whole. A new role name adds one: `bench_hv` above is `bench_01` plus an `hv_psu`. `psu: null` removes the inherited `psu`. Plain keys such as `location` replace the base's value, and `location: null` clears it. A chain of bases is allowed; a chain that loops back to itself fails the load and names the chain.

`base:` links designs. A second physical bench of the same design is not a variant, and `base:` is not how to write it: it is a [station asset](#definition-and-asset).

An error in a base file names the base file and the field, not the variant.

### Templates

A station file with no `hostname:`, no `location:`, and no `resource_name:` or `serial_number:` on any role, that another station file names as its `base:` and that no station asset names with `station:`, is a **template**: a design with no bench behind it. Passing a template to `--station`, or naming one as `default_station`, is an error that tells you to name a station built on it.

```yaml
# stations/bench_design.yaml — a template: no hostname, resource_name or serial_number
instruments:
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
```

```yaml
# stations/bench_01.yaml
base: bench_design
location: Lab A
instruments:
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

A role replaces the inherited role whole, so `bench_01` restates `type` and `driver` next to the `resource_name` it adds. With `bench_design` and `bench_01` in the project, `pytest` runs on `bench_01` (`the only station definition`): a template is not counted when [rule 4](#how-one-station-is-chosen) looks for the one station. `testerkit station list` still prints it, marked `(base of bench_01)`.

A base that carries a `hostname:` or a `resource_name:` on any role is a bench in its own right and stays selectable.

## How one station is chosen

Before it picks, pytest checks every definition folder (`stations/`, `parts/`, `fixtures/`, `assets/`, `sequences/`, `profiles/`, `instruments/`) for two files with the same id and stops on the first pair:

```text
ERROR: .../stations/bench_02.yaml: station id 'bench_02' is also defined in .../stations/old/bench_02.yaml
  Fix: rename one of the files, the file name is the id
```

A pytest run uses exactly one station. TesterKit picks it in this order, first match wins, and prints which rule picked it in the pytest header:

| Order | Rule | Header line |
|---|---|---|
| 1 | `--station <id>` (or a path to a YAML file), or `--station-serial <serial>` | `station:  bench_01   (--station)` or `station:  bench_01   (--station-serial)` |
| 2 | A station asset's `hostname:` equals this machine's hostname, else a station definition's `hostname:` does | `station:  bench_01   (hostname bench-pc-02, asset bench_01_BENCH-0002)` or `station:  bench_01   (hostname bench-pc-01)` |
| 3 | `default_station` in `testerkit.yaml` | `station:  starter   (default_station)` |
| 4 | The project has exactly one station definition that is not a [template](#templates) | `station:  starter   (the only station definition)` |
| 5 | Several definitions and no rule above applies | the run stops before any test |

`--station-serial` names the physical copy, and through its asset the definition. A serial no asset has, a serial that belongs to an asset of a station other than the `--station` you named (or one it builds on with `base:`), or a serial on the assets of two stations (with no `--station`) stops the run with an error that says how to fix it. With `--station` alone, a station asset that names this machine's hostname and that station still applies its facts to the run. `testerkit station check` chooses with these same rules. A run on a copy takes the asset's per-role `resource_name` and `serial_number` and its `location` over the definition's, and records `station_serial_number`, plus `station_manufacturer` and `station_model` from the station definition ([How-to](../../how-to/configuration/configuring-stations.md#a-second-copy-of-the-same-station)).

`--station` and `default_station` are explicit choices: one that names no station file stops the run and lists the stations found, it never falls through to rule 4. For example `pytest --station nope` prints:

```text
ERROR: --station: --station 'nope' matches no station definition (found: bench_01, starter)
  Fix: name an existing station definition, or add stations/nope.yaml
```

Rule 2 loads every station file, so a `hostname:` that a station inherits through `base:` counts. When a base and a variant both match, the variant is chosen. A clash is an error, never a first match: a hostname on a base that two variants build on, two station files or two station assets naming one hostname (compared without regard to case), or a station asset and a station file that name this machine for different stations each stop the run with a message naming both.

Rule 5 prints:

```text
ERROR: station: 2 station definitions found (bench_01, starter) and nothing selects one
  Fix: pass --station <id>, or set default_station in testerkit.yaml
```

A project with no station file runs without a station; that is the bringup case in [Tiers](../overview/tiers.md).

Fixtures and profiles can restrict which stations they accept with a `stations:` list of station definition names. The check runs once, at session start, for a profile and for a fixture with one site or several. A selected station that is not in the list stops the run before any test with one error that names the list:

```text
ERROR: stations: station 'starter' is not in the `stations:` list of fixture 'example_fixture': ['bench_01']
  Fix: choose one of those stations (--station <id>), or add 'starter' to fixture 'example_fixture''s `stations:`
```

A profile with a `stations:` list also requires a station: when none can be detected (the project has no station file), the run stops before any test and the error names the list:

```text
ERROR: stations: no station can be detected, and the profile's `stations:` lists ['bench_02']
  Fix: add a station definition, pass --station <id>, or give a listed station a `hostname:` that matches this machine
```

The rule 5 error also ends with the profile's list when a profile with a `stations:` list is active: ``nothing selects one; the profile's `stations:` lists ['bench_02']``.

With no station chosen, a fixture's list is not checked. A variant passes when its base is in the list. See [Fixtures](fixtures.md) and [Profiles](../../how-to/execution/profiles.md).

A sequence that declares `roles:` maps them to the station's roles by name: a declared role the station does not have fails the sequence's collection with ``roles: `scope` is not a role of station 'bench_01'``. See [Roles in the sequence how-to](../../how-to/execution/sequences.md#roles).

Check what a project holds without running a test:

```bash
testerkit station list
testerkit station show bench_01
```

`list` prints one station id per line, with a base file marked `(base of <variant>)`. A file that fails to load is listed after the good ones as `<id>  (problem: <file>: <field>: <problem>)`, and `list` still exits 0. `show` prints `station: <id>`, then the station as YAML, merged with the definitions it builds on. The YAML leaves out `base:`. For a station that builds on another, a comment naming each file it merged follows the id line, for example `# bench_07 (stations/bench_07.yaml), built on base_bench (stations/base_bench.yaml)`. A second comment line names the folder those paths are relative to: the project folder, or the current folder when no `testerkit.yaml` is found. `testerkit station check` goes further and connects each role without running a test; see [Check the bench](../../how-to/configuration/configuring-stations.md#check-the-bench).

A file left over in `stations/types/` stops the run with `station types were removed`; move its roles into a station definition and use `base:`. A `station_type:` key in a station file fails the load and names `base:` as its replacement.

## Mock mode

`--mock-instruments`, `TESTERKIT_MOCK_INSTRUMENTS=1` or `mock_instruments: true` in `testerkit.yaml` replaces every role with a stand-in; `mock: true` does it for one role. The same station file serves the mock run and the bench run, so a CI machine and the bench differ by one flag. See [Mock mode](../../how-to/configuration/mock-mode.md).

## Next steps

- [Configuring stations](../../how-to/configuration/configuring-stations.md) — write and check a station file
- [Custom drivers](../../how-to/configuration/custom-drivers.md) — the class `driver:` points at
- [Capabilities](capabilities.md) — what `definition:` feeds
- [Fixtures](fixtures.md) — which DUT pin goes to which role's channel
- [Operator UI → Stations](../../reference/operator-ui/stations.md)
