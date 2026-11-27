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

A **station** is the bench: the instruments one test setup has and how to reach them. It is a **station definition** — one YAML file in `stations/`. The file name is the station's id (`bench_01`); the file has no `id:` key. Each key under `instruments:` is a **role**. A role is the name your tests use for an instrument (`psu`, `dmm`); TesterKit registers a pytest fixture with that name. [Tutorial step 7](../../tutorial/07-real-instruments.md) writes one.

TesterKit ships no instrument drivers. `driver:` points at a class you bring (PyMeasure, PyVISA, a vendor library, your own).

## What a role entry says

| Key | Meaning |
|---|---|
| `type` | What kind of instrument fills the role: `dmm`, `psu`, `electronic_load`, `oscilloscope`, `smu`, and so on. Required. The file loads with any string; the known values are the `InstrumentType` list. |
| `driver` | Dotted import path of your driver class. |
| `resource_name` | VISA address, COM port or other connection string. TesterKit passes it to the driver class as its first argument. |
| `definition` | The name of the catalog entry for this instrument model. The catalog entry lists what the model can measure or source; capability matching reads it. See [Capabilities](capabilities.md). |
| `serial_number` | Optional. The serial number of the unit this role is meant to hold. TesterKit accepts and stores the key; it does not yet compare it with the instrument's `*IDN?` reply. |
| `mock`, `mock_config` | Run this role as a stand-in, and the canned values it returns. See [Mock mode](../../how-to/configuration/mock-mode.md). |
| `description` | Free text. |

A real-hardware role needs `driver` or `resource_name`. A role with `mock: true` needs neither.

`type` and `definition` answer different questions. `type` says what the role is (any DMM). `definition` says which model sits there (a 34461A), so the catalog can say what it measures and to what accuracy.

An **asset** is the other half: the record of one physical unit — its serial number, firmware and calibration due date — kept in `assets/`. An asset file is matched to a role by the role's name (`assets/dmm.yaml` for the role `dmm`). [Mock mode](../../how-to/configuration/mock-mode.md#how-it-works) shows what TesterKit reads from one.

The full key list with types is in the [station reference](../../reference/configuration.md#station-yaml) and the [`StationDefinition`](../../reference/data/models.md#model-stationdefinition) model. A key that is not in that list fails the load, naming the key.

## One station, several variants

`base:` builds a station on top of another:

```yaml
# stations/bench_02.yaml
name: Bench 02
base: bench_01
location: Lab B
instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.120::INSTR"
  psu: null
```

`bench_02` inherits everything `bench_01` states and changes only what it writes. A role with the same name replaces the inherited role whole. A new role name adds one. `psu: null` removes the inherited `psu`. Plain keys such as `location` replace the base's value. `bench_02` above has `dmm` only, at a different address.

A base file is a station definition like any other, so a base plus one variant counts as two definitions for [station selection](#how-one-station-is-chosen).

## How one station is chosen

A pytest run uses exactly one station. TesterKit picks it in this order, first match wins, and prints which rule picked it in the pytest header:

| Order | Rule | Header line |
|---|---|---|
| 1 | `--station <id>` (or a path to a YAML file) | `station:  bench_01   (--station)` |
| 2 | A station's `hostname:` equals this machine's hostname | `station:  bench_01   (hostname bench-pc-01)` |
| 3 | `default_station` in `testerkit.yaml` | `station:  starter   (default_station)` |
| 4 | The project has exactly one station definition | `station:  starter   (the only station definition)` |
| 5 | Several definitions and no rule above applies | the run stops before any test |

Rule 5 prints:

```
ERROR: station: 2 station definitions found (bench_01, starter) and nothing selects one
  Fix: pass --station <id>, or set default_station in testerkit.yaml
```

A project with no station file runs without a station; that is the bringup case in [Tiers](../overview/tiers.md).

Fixtures and profiles can restrict which stations they accept with a `stations:` list of station definition names. A selected station that is not in the list stops the run and names the list. A variant passes when its base is in the list. See [Fixtures](fixtures.md) and [Profiles](../../how-to/execution/profiles.md).

Check what a project holds without running a test:

```bash
testerkit station list
testerkit station show bench_01
```

`list` prints one station id per line, with a base file marked `(base of <variant>)`. `show` prints the station with its `base:` resolved: each role with its `type`, `definition` and `resource_name`.

## Mock mode

`--mock-instruments`, `TESTERKIT_MOCK_INSTRUMENTS=1` or `mock_instruments: true` in `testerkit.yaml` replaces every role with a stand-in; `mock: true` does it for one role. The same station file serves the mock run and the bench run, so a CI machine and the bench differ by one flag. See [Mock mode](../../how-to/configuration/mock-mode.md).

## Next steps

- [Configuring stations](../../how-to/configuration/configuring-stations.md) — write and check a station file
- [Custom drivers](../../how-to/configuration/custom-drivers.md) — the class `driver:` points at
- [Capabilities](capabilities.md) — what `definition:` feeds
- [Fixtures](fixtures.md) — which DUT pin goes to which role's channel
- [Operator UI → Stations](../../reference/operator-ui/stations.md)
