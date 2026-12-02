# Step 7: Real Instruments

**Goal:** Connect to real hardware with the ability to mock when unavailable.

## What You'll Build

A test that works with real instruments OR in mock mode using the same code.

## Station Configuration

Define your test station (the bench where you test). The `driver:` value points at a [PyMeasure](https://pymeasure.readthedocs.io/) (or [PyVISA](https://pyvisa.readthedocs.io/)) driver class:

```yaml
# stations/bench_1.yaml
name: "Production Bench 1"
location: "Lab A, Position 1"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config:
      measure_dc_voltage: 3.31    # Method-keyed return for mock mode
      measure_current: 0.1

  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
    mock_config:
      measure_voltage: 5.0
      measure_current: 0.1
```

This defines:
- A station identity and location
- A DMM at a TCP/IP address with mock values
- A PSU on GPIB with mock values

## Instrument Role Fixtures

Each instrument role in the station YAML becomes available to your test by name — list it as a parameter and you get the live instrument. A run uses one station: the only station file in the project, or the one you name with `--station` (see [how one station is chosen](../concepts/configuration/stations.md#how-one-station-is-chosen)):

```python
# tests/test_power.py
def test_output_voltage(psu, dmm, measure):
    """psu and dmm come from the station config."""
    psu.set_voltage(5.0)
    psu.enable_output()

    measure("output_voltage", dmm.measure_dc_voltage())
```

Run with real hardware. A project scaffolded with `testerkit init --tier bench` sets `mock_instruments: true` in `testerkit.yaml`, so every run uses mocks until you turn that off for the run with `--no-mock-instruments`:

```bash
pytest tests/ --station=bench_1 --no-mock-instruments --uut-serial=SN001
```

The pytest header names the station and why it was chosen:

```
station:  bench_1   (--station)
```

Without `--no-mock-instruments` the scaffold's setting wins and the run uses the `mock_config` values. A project whose `testerkit.yaml` has no `mock_instruments:` line runs real hardware without the flag.

## Running with Mock Instruments

When hardware isn't available, add `--mock-instruments`:

```bash
pytest tests/ --station=bench_1 --mock-instruments --uut-serial=SIM001
```

The **same test code** works in both modes.

## How Mock Mode Works

When `--mock-instruments` is set:
1. Mock instruments are used instead of real drivers
2. Responses come from `mock_config` values in station config
3. No hardware required

## Per-Test Mock Values

For tests that need specific mock values, add a `mocks:` block to the step in your [sequence](../how-to/execution/sequences.md). Entries under `limits:` are keyed by the measurement name you pass to `verify`, not by the test name:

```yaml
# sequences/power.yaml
limits:
  output_voltage: {low: 3.2, high: 3.4, unit: V}

steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage
    mocks:
      - {target: dmm.measure_dc_voltage, return_value: 3.31}
      - {target: psu.measure_current, return_value: 0.5}
```

## Mock Value Priority

When running with `--mock-instruments`, a mock value is taken from the first of these that's set:

1. **`mocks:` on a sequence step** (or the `testerkit_mocks` marker inline) — Per-test mock values
2. **Station `mock_config`** — Default for this instrument
3. **`None`** — If nothing else is configured

## CI/CD Configuration

In CI, always run with `--mock-instruments`:

```yaml
# .github/workflows/test.yml
- name: Run tests
  run: |
    pytest tests/ \
      --station=bench_1 \
      --mock-instruments \
      --uut-serial=CI-TEST \
      -v
```

## VISA Address Formats

VISA (Virtual Instrument Software Architecture) is the cross-vendor standard for addressing test instruments — every PyVISA-backed driver uses one of these resource strings.

| Type | Format | Example |
|------|--------|---------|
| TCP/IP | `TCPIP::host::INSTR` | `TCPIP::192.168.1.100::INSTR` |
| GPIB | `GPIB0::address::INSTR` | `GPIB0::5::INSTR` |
| USB | `USB0::vid::pid::serial::INSTR` | `USB0::0x2A8D::0x0101::MY12345::INSTR` |
| Serial | `ASRL/dev/ttyUSB0::INSTR` | `ASRL/dev/ttyUSB0::INSTR` |

## Discovering Instruments

TesterKit ships a CLI that walks the VISA bus and prints what it finds:

```bash
testerkit discover
```

Sample output:

```
Scanning for instruments...

VISA: Found 3 instrument(s)
------------------------------------------------------------
  Keysight 34461A (SN: MY12345678) (TCPIP::192.168.1.100::INSTR)
  Keysight E36312A (SN: MY87654321) (TCPIP::192.168.1.101::INSTR)
  Keithley 2400 (SN: SN98765) (GPIB0::22::INSTR)

Next: testerkit station init
```

Each line shows the manufacturer + model + serial + VISA resource
string (the value that goes in `resource_name:` above). The MCP tool
`testerkit_discover()` returns the same instruments as JSON, with
extra structured fields (`catalog_ref` — the catalog entry matched to
the model — plus separated manufacturer / model / serial / type) that
the CLI doesn't print.

## Writing the Station File From the Bench

`testerkit station init` runs the same scan, asks for a role per instrument, and writes the station file:

```cli
$ testerkit station init --station-id bench_01 --name "Engineering Bench" --location "Lab A"

Discovering instruments...

[1] Keysight E36312A (SN: MY123) (TCPIP0::192.168.1.20::INSTR)
  Assign role (e.g., dmm, psu) or 'skip' [skip]: psu
  Driver class (e.g., pymeasure.instruments.keithley.Keithley2000) []: pymeasure.instruments.keysight.KeysightE36312A
  Created assets/psu.yaml

[2] Keysight 34465A (SN: MY456) (TCPIP0::192.168.1.21::INSTR)
  Assign role (e.g., dmm, psu) or 'skip' [skip]: dmm
  Driver class (e.g., pymeasure.instruments.keithley.Keithley2000) []:
  Created assets/dmm.yaml

Created stations/bench_01.yaml
Created 2 instrument file(s)

Run tests with: pytest --station=bench_01
```

The station file it writes:

```yaml
# stations/bench_01.yaml
name: "Engineering Bench"
location: "Lab A"
instruments:
  psu: {type: "psu", driver: "pymeasure.instruments.keysight.KeysightE36312A", resource_name: "TCPIP0::192.168.1.20::INSTR"}
  dmm: {type: "dmm", resource_name: "TCPIP0::192.168.1.21::INSTR"}
```

The role (`psu`, `dmm`) is what you typed at the prompt. The file has no `mock_config`, so add it before a `--mock-instruments` run needs values. The project now holds two station files (`starter` from `testerkit init` and `bench_01`), so pass `--station=bench_01` — a bare `pytest` stops with `2 station definitions found`.

An **asset** is the record of one physical unit: serial number, firmware, calibration due date. `station init` writes one per instrument, named after its role (`assets/psu.yaml`):

```yaml
# assets/psu.yaml
id: "psu"
protocol: "visa"
driver: "pymeasure.instruments.keysight.KeysightE36312A"
info: {manufacturer: "Keysight", model: "E36312A", serial: "MY123"}
calibration: {}
```

TesterKit attaches an asset to a station role when the asset file is named after the role, so `assets/dmm.yaml` is the record for the role `dmm`. Add a `calibration:` block with a past due date and the run warns:

```yaml
# assets/dmm.yaml
id: "dmm"
protocol: "visa"
info: {manufacturer: "Keysight", model: "34465A", serial: "MY456"}
calibration: {due_date: "2020-01-01"}
```

```
UserWarning: dmm: CALIBRATION EXPIRED (due 2020-01-01, 2522 days overdue)
```

The overdue-day count depends on the day you run it.

## Identity Check {#identity-check}

A real role is checked against the instrument that answers at its resource, when the role declares something to check:

- the `model` of the role's `definition:` file (a copy of a `generic_*` template leaves `model` empty, so set it to pin it), and
- the role's own `serial_number:`.

```yaml
# stations/bench_1.yaml
instruments:
  dmm:
    definition: keysight_34465a     # instruments/keysight_34465a.yaml gives model: "34465A"
    serial_number: "MY456"          # optional: the unit this role must find
    resource_name: "TCPIP0::192.168.1.21::INSTR"
```

The instrument identifies itself through `manufacturer`, `model` and `serial` attributes on its driver (used when `manufacturer` is set), otherwise by answering `*IDN?`. Model and serial number are compared ignoring case and surrounding spaces; the manufacturer is recorded, never compared.

A mismatch stops the run in every test phase, `development` included, and names the role, what was expected, what was found and the resource:

```
dmm: the instrument at 'TCPIP0::192.168.1.21::INSTR' is not the one the role declares (model: expected '34465A', found '34461A'). Fix: point the role's resource_name at the right instrument, or correct the definition's model / the role's serial_number.
```

If the instrument reports no identity at all, the run continues with `UserWarning: dmm: could not query instrument identity, so the declared model / serial number was not verified`. A mocked role is not checked. Each real role writes one `IdentityVerified` event with what was expected (empty when the role declares nothing, or the instrument reports no identity) and what the instrument reported.

Two real roles that share one definition need a `resource_name` or a `serial_number` each, so the check can tell them apart; without one, the session stops at start with a configuration error naming both roles. This duplicate check skips roles with `mock: true`, roles without a `definition:`, and sessions run with `--mock-instruments`.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `UserWarning: dmm: could not load driver class 'pymeasure.instruments.keysight.Keysight34461A'`, then `AttributeError: 'NoneType' object has no attribute 'set_voltage'` in the test (the role fixture is `None`) | The `driver:` path does not import: the package is not installed or the class name is wrong. | `pip install pymeasure` (or `uv add pymeasure`). Verify the full import path in `driver:`. |
| Instrument not responding / timeout | PyVISA can't reach the instrument | Verify resource string with `testerkit discover`. Check network / GPIB cables. |
| `is not the one the role declares` error at connect | The instrument that answered reports a different model or serial number than the role's definition or `serial_number:` | Point the role's `resource_name` at the right instrument, or correct the definition's `model:` / the role's `serial_number:`. See [Identity Check](#identity-check). |
| `CALIBRATION EXPIRED` warning | Cal due date has passed in the instrument asset YAML | Update the `calibration.due_date` field, or accept the warning for development. |
| No `CALIBRATION EXPIRED` warning although the asset's date has passed | The asset file is not named after the station role | Name it `assets/<role>.yaml`; an `id:` line, if present, must match the file name. |
| Mock-mode results stamped as `development` even though you asked for `--test-phase=validation` | When mock instruments are on for the whole session (`--mock-instruments`, `TESTERKIT_MOCK_INSTRUMENTS=1` or `mock_instruments: true` in `testerkit.yaml`), the platform demotes `test_phase` to `development` on the result rows. A single role with `mock: true` does not. The run still passes; the data is just tagged as dev. | Mock data shouldn't pollute validation metrics. Run against real hardware (drop the session-wide mock setting) to keep `validation` in the data. |
| Fixture `psu` not found (or any role) | Station not loaded, or role not defined | Check `--station` flag points to the right file. Verify the role exists in your station YAML. |

## Complete Example

**stations/bench_1.yaml:**
```yaml
name: "Production Bench 1"
location: "Lab A"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
    mock_config:
      measure_voltage: 5.0
```

**sequences/power.yaml:**
```yaml
limits:
  output_voltage:
    low: 3.135
    high: 3.465
    nominal: 3.3
    unit: V

steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage
    mocks:
      - target: dmm.measure_dc_voltage
        return_value: 3.31
```

**tests/test_power.py:**
```python
def test_output_voltage(psu, dmm, verify):
    """Works with real hardware OR mock mode."""
    psu.set_voltage(5.0)
    psu.set_current_limit(1.0)
    psu.enable_output()

    voltage = dmm.measure_dc_voltage()

    psu.disable_output()
    verify("output_voltage", voltage)
```

**Run with hardware:**
```bash
pytest --sequence power --station=bench_1 --uut-serial=SN12345
```

**Run with mocks:**
```bash
pytest --sequence power --station=bench_1 --mock-instruments --uut-serial=SIM001
```

## What You Learned

- Station configuration with instruments and `mock_config`
- Instrument role fixtures from station config (e.g. `psu`, `dmm`)
- `--mock-instruments` flag for hardware-free testing
- Per-test mock values with `mocks` on a sequence step
- VISA address formats

## Continue

How does TesterKit know which station can test which part?

← [Step 6: Part Specifications](06-specifications.md)  |  [Step 8: Capability Matching →](08-capabilities.md)
