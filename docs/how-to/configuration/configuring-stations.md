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
    resource: "TCPIP::192.168.1.100::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource: "GPIB0::5::INSTR"
```

## Station Fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Display name |
| `station_type` | No | Name of the station-type file this station implements; the session checks that the station's instruments cover the type's required roles |
| `hostname` | No | Hostname of the bench machine; on a matching machine the station is selected without `--station` |
| `instruments` | No | Instrument roles for this station; see [Instrument Fields](#instrument-fields) |
| `location` | No | Physical location |
| `timezone` | No | Standard IANA zone name of the station's site (`Region/City`), for example `America/Los_Angeles`. It decides each run's [station day](../../reference/operator-ui/measurements.md#station-days). See [Setting the station's time zone](#setting-the-stations-time-zone) |
| `description` | No | Description |
| `supported_phases` | No | Documents which phases this bench is set up for — shown in the stations UI |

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
| `driver` | At least one of driver/resource (unless `mock: true`) | The driver to load, written `package.module.DriverName` (e.g. `pymeasure.instruments.keysight.Keysight34461A`) |
| `resource` | At least one of driver/resource (unless `mock: true`) | VISA address or connection string |
| `catalog_ref` | No | ID of a catalog entry that declares this instrument's capabilities |
| `channels` | No | Named channel aliases (`dict[str, str]`) |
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
resource: "TCPIP::192.168.1.100::INSTR"
# With port:  resource: "TCPIP::192.168.1.100::5025::SOCKET"
# DNS name:   resource: "TCPIP::dmm.lab.local::INSTR"
```

### GPIB

```yaml
resource: "GPIB0::5::INSTR"   # Board 0, address 5
# Board 1, address 12:  resource: "GPIB1::12::INSTR"
```

### USB

```yaml
resource: "USB0::0x2A8D::0x0101::MY12345::INSTR"
# Format: USB{board}::{vendor}::{part}::{serial}::INSTR
```

### Serial

```yaml
resource: "ASRL/dev/ttyUSB0::INSTR"  # Linux
# Windows:  resource: "ASRLCOM3::INSTR"
```

## Mock Mode Configuration

Configure default values for `--mock-instruments` mode:

```yaml
instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource: "TCPIP::192.168.1.100::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
      measure_current: 0.1
      measure_resistance: 1000
```

### Running in Mock Mode

```bash
pytest tests/ --station=stations/bench_1.yaml --mock-instruments --uut-serial=SIM001
```

The `--mock-instruments` flag uses mock instruments instead of real hardware. Mock values come from `mock_config` in the station, or can be overridden per-test in the sidecar YAML next to your test file (`tests/test_*.yaml`).

## Station Types

A station type is a template — one YAML file per type under `stations/types/<id>.yaml`. It declares the instrument roles (and their `type:` and `driver:`) every station of that type must provide, plus the catalog capability ids the type advertises:

```yaml
# stations/types/voltage_tester.yaml
id: voltage_tester
description: "Basic voltage testing station"
instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
capabilities:
  - keysight.34461a.dc_voltage
  - keysight.e36312a.dc_source
```

```yaml
# stations/types/full_test.yaml
id: full_test
description: "Complete test station"
instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
  scope:
    type: scope
    driver: drivers.scope.MyScope
```

There is no `required:` field on an instrument entry — every role listed under `instruments:` is required, and any role not listed is omitted by definition. `capabilities:` is a list of catalog capability ids (strings), not inline capability dicts.

Reference in station instances:

```yaml
# stations/bench_1.yaml
name: "Production Bench 1"
station_type: voltage_tester
location: "Lab A"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource: "TCPIP::192.168.1.100::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource: "GPIB0::5::INSTR"
```

## Multiple Stations

### Production Lab

```yaml
# stations/prod_bench_1.yaml
name: "Production Bench 1"
location: "Production Floor, Bay 1"

supported_phases:
  - production

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource: "TCPIP::192.168.10.101::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource: "TCPIP::192.168.10.102::INSTR"
```

### Development Lab

```yaml
# stations/dev_bench.yaml
name: "Development Bench"
location: "R&D Lab"

supported_phases:
  - development
  - debug

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource: "USB0::0x2A8D::0x0101::MY12345::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource: "GPIB0::5::INSTR"
  scope:
    type: scope
    driver: drivers.scope.MyScope
    resource: "TCPIP::192.168.1.200::INSTR"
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
    catalog_ref: generic_dmm
    mock_config:
      measure_dc_voltage: 3.31
      measure_current: 0.1
  psu:
    type: psu
    mock: true
    catalog_ref: generic_psu
    mock_config:
      measure_voltage: 5.0
```

Run in CI:
```bash
pytest tests/ --station=stations/ci_station.yaml --mock-instruments --uut-serial=CI-TEST
```

## Selecting a fixture at run time

Stations don't pin a fixture themselves. The active fixture is selected by `--fixture=...` on the pytest command line (or by a profile that sets it). The plugin validates that the fixture's `part_id` / `part_family` matches the active part spec before any test runs.

```bash
pytest tests/ \
  --station=bench_1 \
  --fixture=fixtures/power_board_fixture.yaml \
  --uut-serial=SN001
```

See [Fixtures](../../concepts/configuration/fixtures.md) for the pin-to-instrument mapping model.

## Capability Declarations

A station instance (`stations/<id>.yaml`) does not carry a `capabilities:` field — capabilities are derived from each instrument's catalog entry when the station loads. See [Capabilities](../../concepts/configuration/capabilities.md) for how capability matching works.

If you want to advertise a fixed capability set as part of a *type* (so concrete stations of that type are guaranteed to provide it), declare it on the **station type**, not on the instance, as a list of catalog capability ids:

```yaml
# stations/types/voltage_bench.yaml
id: voltage_bench
description: "Generic DC + AC voltage bench"
instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
capabilities:
  - keysight.34461a.dc_voltage
  - keysight.34461a.ac_voltage
  - keysight.e36312a.dc_source
```

To customize the capabilities a specific instrument provides, edit that instrument's catalog YAML (`instruments/<vendor>/<model>.yaml`) — not the station file.

## Validation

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
3. **Document supported phases** — `supported_phases:` records which phases this bench is set up for; it is shown in the stations UI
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
    resource: "USB0::0x2A8D::0x0101::MY12345::INSTR"
```

### Full Production

```yaml
name: "Production Station"
location: "Production Floor"

instruments:
  dmm_1:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource: "TCPIP::192.168.1.101::INSTR"
  dmm_2:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource: "TCPIP::192.168.1.102::INSTR"
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource: "TCPIP::192.168.1.103::INSTR"
  eload:
    type: eload
    driver: drivers.eload.MyELoad
    resource: "TCPIP::192.168.1.104::INSTR"
  scope:
    type: scope
    driver: drivers.scope.MyScope
    resource: "TCPIP::192.168.1.105::INSTR"
```

## Next Steps

- [Stations Concept](../../concepts/configuration/stations.md) — Understanding stations
- [Capabilities](../../concepts/configuration/capabilities.md) — Capability matching
- [Custom drivers](custom-drivers.md) — Build a non-VISA driver
