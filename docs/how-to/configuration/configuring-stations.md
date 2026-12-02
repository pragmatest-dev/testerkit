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

## Station Fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Display name |
| `base` | No | The name of another station definition this one builds on; see [Variants with `base:`](#variants-with-base) |
| `hostname` | No | Hostname of the bench machine; on a matching machine the station is selected without `--station` |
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

  ```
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
| `type` | Yes | Instrument type (dmm, psu, etc.) |
| `driver` | At least one of `driver` / `resource_name` (unless `mock: true`) | The driver to load, written `package.module.DriverName` (e.g. `pymeasure.instruments.keysight.Keysight34461A`) |
| `resource_name` | At least one of `driver` / `resource_name` (unless `mock: true`) | VISA address or connection string; passed to the driver class as its first argument |
| `definition` | No | Name of the catalog entry for this instrument model; capability matching reads it |
| `serial_number` | No | Serial number of the unit this role is meant to hold. Stored; not yet compared with the instrument's reply |
| `description` | No | Human-readable description |
| `mock` | No | Always mock this instrument (even without `--mock-instruments`). Default `false` |
| `mock_config` | No | Return values when running in mock mode |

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
resource_name: "TCPIP::192.168.1.100::INSTR"
# With port:  resource_name: "TCPIP::192.168.1.100::5025::SOCKET"
# DNS name:   resource_name: "TCPIP::dmm.lab.local::INSTR"
```

### GPIB

```yaml
resource_name: "GPIB0::5::INSTR"   # Board 0, address 5
# Board 1, address 12:  resource_name: "GPIB1::12::INSTR"
```

### USB

```yaml
resource_name: "USB0::0x2A8D::0x0101::MY12345::INSTR"
# Format: USB{board}::{vendor}::{part}::{serial}::INSTR
```

### Serial

```yaml
resource_name: "ASRL/dev/ttyUSB0::INSTR"  # Linux
# Windows:  resource_name: "ASRLCOM3::INSTR"
```

## Mock Mode Configuration

Configure default values for `--mock-instruments` mode:

```yaml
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

`bench_hv` has `bench_1`'s `dmm` and `psu` and its own `hv_psu`. A role with the same name replaces the inherited role whole; a new role name adds one; `psu: null` removes the inherited `psu`. A key such as `location` replaces the base's value. Check the result with `testerkit station show bench_hv`. A base file counts as a station definition when TesterKit picks the station, so a project with `bench_1` and `bench_hv` needs `--station` or `default_station`; see [How one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen).

`base:` links designs. A second physical bench of the same design is not a variant: it is an asset record, which TesterKit does not yet keep for stations, so do not write it as a `base:` file.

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

`testerkit station list` names every station definition in the project; `testerkit station show <id>` prints one with `base:` resolved. `list` prints a file that fails to load as a `problem` line, after the good ones, and still exits 0:

```cli
$ testerkit station list
bench_1
starter
bad  (problem: /path/to/project/stations/bad.yaml: name: Field required)
```

`station show bad` prints the same message with its fix and exits 1. A run that names its station with `--station` ignores the other files; a run that does not name one loads every station file to look for a `hostname:` match, so one broken file stops it with the same message.

To validate a station file before a run, point pytest at it — a bad config fails fast:

```bash
pytest --collect-only --station=stations/bench_1.yaml
```

A missing required field or a type mismatch stops pytest with a usage error before any test is collected. The message names the file, the field, and the problem: `stations/bench_1.yaml: name: Field required`.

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
name: "Simple DMM Station"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "USB0::0x2A8D::0x0101::MY12345::INSTR"
```

### Full Production

```yaml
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
