# Configuring Stations

This guide covers station configuration for different environments.

## Basic Station Config

```yaml
# stations/bench_1.yaml
name: "Production Bench 1"
location: "Lab A"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
```

## Write the station from the bench

```cli
$ testerkit station setup
Scanning for instruments...
  Keysight E36312A (SN: MY123) (TCPIP0::192.168.1.20::INSTR)
  Keysight 34465A (SN: MY456) (TCPIP0::192.168.1.21::INSTR)
Station id (existing: starter) [starter]: bench_01
  Keysight E36312A (TCPIP0::192.168.1.20::INSTR): role name (skip to leave it out) [psu]: psu
  Keysight E36312A (TCPIP0::192.168.1.20::INSTR): calibration due (YYYY-MM-DD, blank to skip): 2027-01-15
  Keysight 34465A (TCPIP0::192.168.1.21::INSTR): role name (skip to leave it out) [dmm]: dmm
  Keysight 34465A (TCPIP0::192.168.1.21::INSTR): calibration due (YYYY-MM-DD, blank to skip):

Changes:
  add role psu: type psu, definition keysight_e36312a, resource_name TCPIP0::192.168.1.20::INSTR
  add role dmm: type dmm, definition keysight_34465a, resource_name TCPIP0::192.168.1.21::INSTR
  set assets/keysight_e36312a_MY123.yaml cal_due 2027-01-15
  set hostname bench-pc-01
Write these changes? [y/N]: y
Written. Check them with: testerkit validate
```

`station setup` scans every instrument discovery plugin (`--protocol NAME`, repeatable, limits the scan), then asks only what a scan cannot know:

- **Station id.** The station file to write or update.
- **Role name per instrument.** Answer `skip` to leave an instrument out. A role already in the file at the same `resource_name` keeps its name without asking.
- **Type of an instrument model with no definition in the project.** TesterKit then writes `instruments/<id>.yaml` for it, where the id is the manufacturer and model in lowercase with each run of other characters replaced by `_` (Keysight 34465A gives `keysight_34465a`).
- **Calibration due date, for each instrument that reports a serial.** Leave it blank to skip. A date writes or updates that unit's asset record; see [Instrument assets](#instrument-assets).

It shows the differences from the files on disk and writes only after you confirm (`--yes` writes without asking). Comments in a station file that it rewrites are not kept. Run it again after any bench change: it lists only what differs, and says `No changes` when the files already match.

The first bench of a station keeps its facts in the station file: `station setup` writes the roles with their `resource_name`s and, when the file has no `hostname:`, this machine's hostname. Run on a second machine, for a station whose file names another machine or that already has copy records, it changes the shared station file not at all. It asks for the serial number of this copy (the PC name is the default) and writes an [asset record](#a-second-copy-of-the-same-station) with this machine's `hostname` and each role's changed `resource_name` (and the `serial_number` of a role that pins one the scan no longer finds). A role is matched to its instrument by address, else by definition when one role has that definition; a further copy cannot add a role, so an instrument with no role is left out until the role is added to the station definition.

The sample assumes the project already has `instruments/keysight_e36312a.yaml` and `instruments/keysight_34465a.yaml`; on a first bench the role name defaults to the definition's `type` (for a model with no definition, the new definition's id); on a further copy an instrument matched to no role defaults to `skip`. An instrument that answers without a manufacturer and model is listed as `could not identify` and left out; one the plugins never find is not listed. `station setup` writes no `driver:` and no `mock_config:`; add them by hand. With `starter` and `bench_01` both in the project, pass `--station=bench_01` (see [How one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen)).

The built-in plugins scan VISA, NI, serial and LXI. For a bus they do not cover, see [Writing a discovery plugin](../../integration/runtime/instruments.md#writing-a-discovery-plugin).

## Station Fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | No | Display name; defaults to the file name |
| `base` | No | The name of another station definition this one builds on; see [Variants with `base:`](#variants-with-base) |
| `hostname` | No | Hostname of the bench machine; on a matching machine the station is selected without `--station` |
| `manufacturer`, `model`, `revision` | No | The station as a product; recorded on every run as `station_manufacturer` and `station_model` |
| `instruments` | No | Instrument roles for this station; see [Instrument Fields](#instrument-fields) |
| `location` | No | Physical location |
| `timezone` | No | Standard IANA zone name of the station's site (`Region/City`), for example `America/Los_Angeles`. It decides each run's [station day](../../reference/operator-ui/measurements.md#station-days). See [Setting the station's time zone](#setting-the-stations-time-zone) |
| `description` | No | Description |

The file name is the station's id (`bench_1.yaml` is `bench_1`); the file has no `id:` key.

## Setting the station's time zone

`timezone` decides which station day each run lands on, wherever TesterKit groups runs by day (Measurements, Metrics, daily summaries). Set it on a station whose machine clock is not on site time, such as a container or CI machine on UTC:

```yaml
# stations/bench_1.yaml
name: "Production Bench 1"
timezone: America/Los_Angeles
```

- **Name format.** Use a standard IANA zone name in `Region/City` form, such as `America/Los_Angeles` or `Europe/Berlin`. Write names exactly as listed, with this capitalization: on Linux `america/los_angeles` fails.
- **Bad name.** pytest stops before any test runs with a usage error that contains the validation message:

  ```text
  ERROR: stations/bench_1.yaml: timezone: Value error, timezone 'america/los_angeles' is not a known IANA zone name
  ```

- **Daylight saving.** TesterKit works out the offset from the zone at each run's start time, so `America/Los_Angeles` follows daylight saving with no YAML change. Fixed-offset names (`Etc/GMT+8`, `EST`) are accepted but do not follow daylight saving. Use a `Region/City` name.
- **Forward only.** The offset is recorded when a run starts. Setting or changing `timezone` affects runs started afterward; runs already recorded keep the offset they have.
- **Check it.** Run one test, then look at the run's `station_utc_offset_minutes` and `station_timezone` fields ([parquet schema](../../reference/data/parquet-schema.md)), or at the Measurements trend axis label, for example `Day (station time, America/Los_Angeles)`.

Leave `timezone` unset when the machine's own zone is already the site's zone. With it unset, TesterKit records the offset from the machine clock and, when it can determine it, the zone name. When it cannot, day labels show `UTC±hh:mm` without a name; set `timezone` to give them one.

A wrong zone overrides a correct machine clock. When you copy a station YAML from another site, change or remove its `timezone`, or every run from the new station lands on the wrong station day.

## Instrument Fields

Per [`StationInstrumentConfig`](../../reference/data/models.md):

| Field | Required | Description |
|-------|----------|-------------|
| `type` | `type` or `definition` | Instrument type (dmm, psu, etc.); left out, it comes from the role's `definition` |
| `driver` | One of `driver`, `resource_name`, `definition`, `serial_number` (unless `mock: true`) | The driver to load, written `package.module.DriverName` (e.g. `pymeasure.instruments.keysight.Keysight34461A`) |
| `resource_name` | One of `driver`, `resource_name`, `definition`, `serial_number` (unless `mock: true`) | VISA address or connection string; passed to the driver class as its first argument |
| `definition` | No | Id of an instrument definition in the project's `instruments/` folder (a name with no such file fails the load); capability matching reads it, and an [instrument asset](#instrument-assets) is found through it |
| `serial_number` | No | Serial number of the unit this role must find, written as quoted text (`"0123"` keeps its leading zero). A real role compares it with the serial the instrument reports, ignoring case and surrounding spaces; a difference stops the run. See [Identity Check](../../tutorial/07-real-instruments.md#identity-check) |
| `description` | No | Human-readable description |
| `mock` | No | Always mock this instrument (even without `--mock-instruments`). Default `false` |
| `mock_config` | No | Return values when running in mock mode |

Each role needs a `driver:` (on the role or its definition) or a `resource_name:`. `testerkit validate` reports a role with neither, or a `driver:` that does not import, unless the role says `mock: true`; a run reports it before step 1 for every role it does not mock.

## Using a station's instruments in a test

Each role under `instruments:` becomes a pytest fixture of the same name. A `dmm:` role gives you a `dmm` fixture; `psu:` gives `psu`. Rename the role, rename the fixture.

```python
def test_rail_voltage(dmm, psu):
    psu.voltage = 5.0
    reading = dmm.measure_dc_voltage()
    assert 3.2 < reading < 3.4
```

The fixtures are session-scoped — TesterKit connects each instrument once and shares the driver instance across all tests in the run.

## VISA Addresses

### TCP/IP (LAN)

```yaml
# stations/bench_01.yaml (under instruments.dmm:)
resource_name: "TCPIP::192.168.1.100::INSTR"
# With port:  resource_name: "TCPIP::192.168.1.100::5025::SOCKET"
# DNS name:   resource_name: "TCPIP::dmm.lab.local::INSTR"
```

### GPIB

```yaml
# stations/bench_01.yaml (under instruments.dmm:)
resource_name: "GPIB0::5::INSTR"   # Board 0, address 5
# Board 1, address 12:  resource_name: "GPIB1::12::INSTR"
```

### USB

```yaml
# stations/bench_01.yaml (under instruments.dmm:)
resource_name: "USB0::0x2A8D::0x0101::MY12345::INSTR"
# Format: USB{board}::{vendor}::{part}::{serial}::INSTR
```

### Serial

```yaml
# stations/bench_01.yaml (under instruments.dmm:)
resource_name: "ASRL/dev/ttyUSB0::INSTR"  # Linux
# Windows:  resource_name: "ASRLCOM3::INSTR"
```

## Mock Mode Configuration

Configure default values for `--mock-instruments` mode:

```yaml
# stations/bench_1.yaml
instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
      measure_current: 0.1
      measure_resistance: 1000
```

### Running in Mock Mode

```bash
pytest tests/ --station=stations/bench_1.yaml --mock-instruments --uut-serial=SIM001
```

The `--mock-instruments` flag uses mock instruments instead of real hardware. Mock values come from `mock_config` in the station, or can be overridden per step with `mocks:` in a [sequence](../execution/sequences.md) (see [Mock mode](mock-mode.md)).

## Variants with `base:`

A bench of a different design — the same instruments plus one more — names the first bench with `base:` and writes only what is added or changed:

```yaml
# stations/bench_1.yaml
name: "Production Bench 1"
location: "Lab A"
instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
```

```yaml
# stations/bench_hv.yaml
name: "High-Voltage Bench"
base: bench_1
instruments:
  hv_psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::7::INSTR"
```

`bench_hv` has `bench_1`'s `dmm` and `psu` and its own `hv_psu`. A role with the same name replaces the inherited role whole; a new role name adds one; `psu: null` removes the inherited `psu`. A key such as `location` replaces the base's value. Check the result with `testerkit station show bench_hv`. A base file that carries a `hostname:`, a `location:`, or a role's `resource_name:` or `serial_number:` counts as a station definition when TesterKit picks the station, and so does one a station asset record names; a base file with none of these is a template and is skipped (`default_station` cannot name a template). `bench_1` here has `resource_name:` values, so a project with `bench_1` and `bench_hv` needs `--station` or `default_station`; see [How one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen).

`base:` links designs. A second physical bench of the same design is not a variant: it is a station asset record; see [A second copy of the same station](#a-second-copy-of-the-same-station).

## Instrument assets

An instrument asset records one physical unit: its serial number and calibration. TesterKit finds it at connect from what the driver reports, not from the role name:

```yaml
# assets/keysight_34461a_MY12345678.yaml — any file name works
instrument: keysight_34461a        # the instrument definition this unit is a copy of
serial_number: "MY12345678"        # quoted: a serial is text
cal_last: 2026-01-15
cal_due: 2027-01-15
cal_certificate: CAL-2026-1234
cal_lab: Acme Calibration
location: Lab A
```

- **Kind.** A file in `assets/` is an instrument, fixture or station asset by which one key it has: `instrument:`, `fixture:` or `station:`. A file with none of them, or more than one, fails the load.
- **Identity.** An asset is its definition plus its serial number; two files with the same pair are a load error. The file name is free.
- **Match.** At connect, the role's `definition:` and the serial the driver reports find the asset: the one whose `instrument:` is that definition (or a definition it builds on with `base:`) and whose `serial_number` is that serial. The role's own `serial_number:` pin stands in when the driver reports none. The reported model is checked against the definition; it does not find the asset. A role with no `definition:`, or with neither a reported serial nor its own `serial_number:`, finds none. A mocked role never looks up an asset.
- **Serials.** A serial is free text and compares exactly as written; only surrounding spaces are ignored. `ab1` and `AB1` are two units.
- **Calibration.** The asset's `cal_due` warns when it is past or less than 30 days away, as in [Calibration warnings](../../tutorial/07-real-instruments.md#calibration-warnings). A driver with a `cal_due` attribute (a date or an ISO date string) reports its own date; TesterKit keeps it apart from the asset's, and the run's `cal_due` is the driver's when it reported one.
- **Run record.** Each instrument in a run records `identity_source` and `cal_source`, each `reported` (from the driver), `config` or `none`. For identity, `config` means the role's `serial_number`; for calibration, it means an asset supplied the date.

`station setup` writes an instrument asset when you give it a calibration due date.

## A second copy of the same station

```yaml
# assets/bench_01_BENCH-0002.yaml
station: bench_01                  # the station definition this copy is of
serial_number: "BENCH-0002"
hostname: bench-pc-02              # this machine selects this copy
location: Lab B
instruments:
  dmm:
    resource_name: "TCPIP::192.168.2.100::INSTR"
    serial_number: "MY99999999"
```

A station asset changes only each role's `resource_name` and `serial_number`, and `location`; it cannot add a role or change `driver:`, `definition:`, `type:` or `mock:`. A role the station does not have is an error. One `hostname` names one station asset.

A run records the copy's `station_serial_number`, and the definition's `station_manufacturer` and `station_model`. Name the copy at run time:

```bash
pytest tests/ --station-serial BENCH-0002
```

`--station-serial` finds the asset with that serial and so the station it belongs to. A serial no asset has is an error telling you to add the asset record; a serial that belongs to another station than the `--station` you named is an error naming both; a serial on assets of two stations needs `--station` as well. With `--station` alone, a station asset that names this machine's hostname and that station still lays its facts over it. Without either, a station asset whose `hostname` is this machine's chooses the copy; see [How one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen).

For a fixture copy, `--fixture-serial` (or `TESTERKIT_FIXTURE_SERIAL`) works the same way; see [Fixtures](../../concepts/configuration/fixtures.md#serialized-and-active-fixtures).

## Multiple Stations

### Production Lab

```yaml
# stations/prod_bench_1.yaml
name: "Production Bench 1"
location: "Production Floor, Bay 1"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.10.101::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "TCPIP::192.168.10.102::INSTR"
```

### Development Lab

```yaml
# stations/dev_bench.yaml
name: "Development Bench"
location: "R&D Lab"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "USB0::0x2A8D::0x0101::MY12345::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
  scope:
    type: scope
    driver: drivers.scope.MyScope
    resource_name: "TCPIP::192.168.1.200::INSTR"
```

### CI/CD

```yaml
# stations/ci_station.yaml
name: "CI Environment"
description: "For automated testing with --mock-instruments"
timezone: UTC  # CI machines run on UTC; set the site's zone instead if station days should follow it

instruments:
  dmm:
    type: dmm
    mock: true
    definition: generic_dmm
    mock_config:
      measure_dc_voltage: 3.31
      measure_current: 0.1
  psu:
    type: psu
    mock: true
    definition: generic_psu
    mock_config:
      measure_voltage: 5.0
```

`generic_dmm` and `generic_psu` are templates. Copy each into the project's `instruments/` folder first with `testerkit instrument new --from generic_dmm` (and `--from generic_psu`); `definition:` then names the copy.

Run in CI:
```bash
pytest tests/ --station=stations/ci_station.yaml --mock-instruments --uut-serial=CI-TEST
```

## Selecting a fixture at run time

Stations don't pin a fixture themselves. The active fixture is selected by `--fixture=...` on the pytest command line (or by a profile that sets it). The fixture's `part_id` / `part_family` do not take part in selection and are not checked against the active part. The one check at session start is the fixture's optional `stations:` list: a station outside it stops the run with one error.

```bash
pytest tests/ \
  --station=bench_1 \
  --fixture=fixtures/power_board_fixture.yaml \
  --uut-serial=SN001
```

See [Fixtures](../../concepts/configuration/fixtures.md) for the pin-to-instrument mapping model.

## Capability Declarations

A station file has no `capabilities:` key. What a station can measure or source comes from each role's `definition:` — the catalog entry for that instrument model. See [Capabilities](../../concepts/configuration/capabilities.md) for how capability matching works.

To customize the capabilities a specific instrument provides, edit that instrument's catalog YAML (`instruments/<vendor>/<model>.yaml`) — not the station file.

## Validation

`testerkit station list` names every station definition in the project; `testerkit station show <id>` prints one as YAML, merged with the definitions it builds on. The output leaves out `base:` and starts with a comment naming each file it merged, for example `# bench_07 (stations/bench_07.yaml), built on base_bench (stations/base_bench.yaml)`. A second comment line names the folder those paths are relative to: the project folder, or the current folder when no `testerkit.yaml` is found. `list` prints a file that fails to load as a `problem` line, after the good ones, and still exits 0:

```cli
$ testerkit station list
bench_1
starter
bad  (problem: /path/to/project/stations/bad.yaml: timezone: Value error, timezone 'america/los_angeles' is not a known IANA zone name)
```

`station show bad` prints the same message with its fix and exits 1. A run that names its station with `--station` ignores the other files; a run that does not name one loads every station file to look for a `hostname:` match, so one broken file stops it with the same message.

To validate a station file before a run, point pytest at it — a bad config fails fast:

```bash
pytest --collect-only --station=stations/bench_1.yaml
```

A bad value or an unknown key stops pytest with a usage error before any test is collected. The message names the file, the field, and the problem, as in the `timezone` example above.

### Check the bench

`testerkit validate` reads files. `testerkit station check` connects to the hardware:

```cli
$ testerkit station check bench_01
station: bench_01 (--station)
  psu: reachable; identity reported; calibration config, due 2027-01-15 (409 days)
  dmm: identity mismatch: dmm: the instrument at 'TCPIP0::192.168.1.21::INSTR' is not the one the role declares (model: expected '34465A', found '34461A'). Fix: point the role's resource_name at the right instrument, or correct the definition's model / the role's serial_number.
$ echo $?
1
```

Each role is connected as a run connects it, without any test. The line per role says whether the instrument answers, whether its reported model and serial match the role, where identity and calibration came from (`reported`, `config` or `none`), and the calibration due date with days remaining. A mocked role prints `mocked: no hardware checked`. One failing role does not stop the others; the exit code is 1 if any role fails.

A role that cannot connect prints `not reachable:` and the error; a role with no calibration date prints `no date`. `station check` chooses the station exactly as a run does (see [How one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen)), so it checks the station and copy `pytest` would run on. `--station-serial S` checks the copy with that serial. The first line says which station, which copy and why. Two roles of one model with no `resource_name` or `serial_number` to tell them apart stop the check with the same error a run gives. The days remaining depend on the day you run it.

## Shared Instruments (Multi-UUT)

When a multi-UUT fixture runs sites in parallel and more than one site uses the same instrument role, TesterKit connects that instrument once and shares it across sites — no extra config. See [Multi-UUT testing](../execution/multi-uut-testing.md).

## Best Practices

1. **Use descriptive station IDs** — `prod_bench_1` not `station1`
2. **Include location** — Helps operators find equipment
3. **Share with `base:`** — a bench design that adds or swaps a few instruments on another design names it with `base:` and lists only the differences
4. **Create a CI station** — Fully mocked for automated tests; keep one `stations/ci_station.yaml` with `mock: true` on every instrument
5. **Version control** — Track station YAML changes alongside test code

## Common Configurations

### Single DMM

```yaml
# stations/bench_1.yaml
name: "Simple DMM Station"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "USB0::0x2A8D::0x0101::MY12345::INSTR"
```

### Full Production

```yaml
# stations/bench_1.yaml
name: "Production Station"
location: "Production Floor"

instruments:
  dmm_1:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.101::INSTR"
  dmm_2:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.102::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "TCPIP::192.168.1.103::INSTR"
  eload:
    type: eload
    driver: drivers.eload.MyELoad
    resource_name: "TCPIP::192.168.1.104::INSTR"
  scope:
    type: scope
    driver: drivers.scope.MyScope
    resource_name: "TCPIP::192.168.1.105::INSTR"
```

## Next Steps

- [Stations Concept](../../concepts/configuration/stations.md) — Understanding stations
- [Capabilities](../../concepts/configuration/capabilities.md) — Capability matching
- [Custom drivers](custom-drivers.md) — Build a non-VISA driver
