# Step 7: Real Instruments

**Goal:** Connect to real hardware with the ability to mock when unavailable.

## What You'll Build

A test that works with real instruments OR in mock mode using the same code.

## Station Configuration

Define your test station (the bench where you test). The `driver:` value is the import path of a driver class. `drivers.dmm.DMM` is the class from [step 2](02-mock-instruments.md), with its method filled in to talk to your meter. Write `drivers/psu.py` in the same way, with a class `PSU` that has the methods the tests below call: `set_voltage`, `set_current_limit`, `enable_output` and `disable_output`. A class from a library such as [PyMeasure](https://pymeasure.readthedocs.io/) works too, with that library's own names; see [Using PyMeasure Drivers](../integration/runtime/instruments.md#using-pymeasure-drivers).

```yaml
# stations/bench_1.yaml
name: "Production Bench 1"
location: "Lab A, Position 1"

instruments:
  dmm:
    type: dmm
    driver: drivers.dmm.DMM
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config:
      measure_dc_voltage: 3.31    # Method-keyed return for mock mode
      measure_current: 0.1

  psu:
    type: psu
    driver: drivers.psu.PSU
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
    try:
        psu.enable_output()
        measure("output_voltage", dmm.measure_dc_voltage())
    finally:
        psu.disable_output()    # runs even when the test fails
```

Run with real hardware. A project scaffolded with `testerkit init --tier bench` sets `mock_instruments: true` in `testerkit.yaml`, so every run uses mocks until you turn that off for the run with `--no-mock-instruments`:

```bash
pytest tests/ --station=bench_1 --no-mock-instruments --uut-serial=SN001
```

The pytest header names the station and why it was chosen:

```text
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

```text
Scanning for instruments...

VISA: Found 3 instrument(s)
------------------------------------------------------------
  Keysight 34461A (SN: MY12345678) (TCPIP::192.168.1.100::INSTR)
  Keysight E36312A (SN: MY87654321) (TCPIP::192.168.1.101::INSTR)
  Keithley 2400 (SN: SN98765) (GPIB0::22::INSTR)

Next: testerkit station setup
```

Each line shows the manufacturer + model + serial + VISA resource
string (the value that goes in `resource_name:` above). The MCP tool
`testerkit_discover()` returns the same instruments as JSON, with
extra structured fields (`catalog_ref` — the catalog entry matched to
the model — plus separated manufacturer / model / serial / type) that
the CLI doesn't print.

## Writing the Station File From the Bench

`testerkit station setup` runs the same scan, asks for a role per instrument, and writes the station file:

```cli
$ testerkit station setup
Scanning for instruments...
  Keysight E36312A (SN: MY123) (TCPIP0::192.168.1.20::INSTR)
  Keysight 34465A (SN: MY456) (TCPIP0::192.168.1.21::INSTR)
Station id (existing: starter) [starter]: bench_01
  Keysight E36312A (TCPIP0::192.168.1.20::INSTR): role name (skip to leave it out) [keysight_e36312a]: psu
  Type of Keysight E36312A [other]: psu
  Keysight E36312A (TCPIP0::192.168.1.20::INSTR): calibration due (YYYY-MM-DD, blank to skip):
  Keysight 34465A (TCPIP0::192.168.1.21::INSTR): role name (skip to leave it out) [keysight_34465a]: dmm
  Type of Keysight 34465A [other]: dmm
  Keysight 34465A (TCPIP0::192.168.1.21::INSTR): calibration due (YYYY-MM-DD, blank to skip): 2020-01-01

Changes:
  add role psu: type psu, definition keysight_e36312a, resource_name TCPIP0::192.168.1.20::INSTR
  add role dmm: type dmm, definition keysight_34465a, resource_name TCPIP0::192.168.1.21::INSTR
  write instruments/keysight_e36312a.yaml
  write instruments/keysight_34465a.yaml
  set assets/keysight_34465a_MY456.yaml cal_due 2020-01-01
  set hostname bench-pc-01
Write these changes? [y/N]: y
Written. Check them with: testerkit validate
```

Each role is the name you typed at the prompt. The scan knows the manufacturer, model and serial; the prompts cover what it cannot: the role, the instrument type of a model the project has no definition for, and a calibration due date. The date here is already past so the next run shows a warning.

The station file it wrote:

```yaml
# stations/bench_01.yaml
hostname: "bench-pc-01"
instruments:
  psu:
    type: "psu"
    resource_name: "TCPIP0::192.168.1.20::INSTR"
    definition: "keysight_e36312a"
    mock: false
    mock_config: {}
  dmm:
    type: "dmm"
    resource_name: "TCPIP0::192.168.1.21::INSTR"
    definition: "keysight_34465a"
    mock: false
    mock_config: {}
```

The setup wrote `hostname:` (this machine's name; `bench-pc-01` here) because the station file had none. The file has no `driver:`, because `station setup` writes only each role's type, definition and resource name; a role whose definition names a driver takes it from the definition. It has an empty `mock_config`; add the driver (as in the first station file above) and `mock_config` values before a `--mock-instruments` run needs them. The project now holds two station files (`starter` from `testerkit init` and `bench_01`). On the machine named in `hostname:` a bare `pytest` selects `bench_01`; on any other machine it stops with `2 station definitions found`, so pass `--station=bench_01` there.

An **asset** is the record of one physical unit: serial number and calibration. `station setup` wrote one for the dmm because you gave it a due date. TesterKit finds it at connect from the role's definition and the serial the instrument reports, not from the role name:

```yaml
# assets/keysight_34465a_MY456.yaml
serial_number: "MY456"
instrument: "keysight_34465a"
cal_due: 2020-01-01
```

See [Instrument assets](../how-to/configuration/configuring-stations.md#instrument-assets) for every asset field and [Stations](../concepts/configuration/stations.md#definition-and-asset) for how a definition and an asset differ.

## Calibration Warnings

Run against the bench. The dmm's asset says its calibration is overdue, so the run warns:

```text
UserWarning: dmm: CALIBRATION EXPIRED (due 2020-01-01, 2522 days overdue)
```

The overdue-day count depends on the day you run it. A due date less than 30 days away warns `calibration due soon`.

Check every role, without running a test:

```cli
$ testerkit station check bench_01
station: bench_01 (--station)
  psu: reachable; identity reported; calibration none, no date
  dmm: reachable; identity reported; calibration config, due 2020-01-01 (-2522 days)
```

`station check` exits 1 if any role fails to connect or does not answer when asked for its identity (both `not reachable`), or reports a different model or serial than the role declares (`identity mismatch`). See [Configuring stations](../how-to/configuration/configuring-stations.md#check-the-bench).

## Identity Check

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

The instrument identifies itself through `manufacturer`, `model` and `serial` attributes on its driver (used when `manufacturer` is set), otherwise by answering `*IDN?`, with the attributes filling what the reply leaves out. Whatever it does report is compared, also when other fields are missing. Model and serial number are compared ignoring case and surrounding spaces; the manufacturer is recorded, never compared.

The check runs before step 1, for every real role a selected test takes as an argument or a sequence step names. Take roles as test arguments (`def test_x(dmm)`) so they are connected and checked before step 1: a wrong instrument is then caught before the run starts. A role looked up by name in a test body (`instrument("dmm")`) connects and is checked the first time it is asked for; a mismatch there, or a role that cannot connect, errors that step and stops the run where it happens. A mismatch stops the run in every test phase, `development` included, and names the role, what was expected, what was found and the resource:

```text
dmm: the instrument at 'TCPIP0::192.168.1.21::INSTR' is not the one the role declares (model: expected '34465A', found '34461A'). Fix: point the role's resource_name at the right instrument, or correct the definition's model / the role's serial_number.
```

Outside `development`, a run also does not start when the instrument can report its identity and does not answer: asking it raises an error or times out, or everything it gives (the attributes and the `*IDN?` reply) is empty, `None` or blank. This holds under `--rehearse` too, and whether or not the role declares a model or serial number. The message names the role, the address and the error:

```text
dmm: the instrument at 'TCPIP0::192.168.1.21::INSTR' did not answer when asked for its identity (TimeoutError: timed out). Expected model '34465A', serial number 'MY456'. Fix: check the address, the cabling and that the instrument is on, or correct the driver's identity reading.
```

A role looked up by name stops the run the same way when it is first asked for. In `development` this is a `UserWarning` and the run continues.

A driver with no way to report an identity (no `manufacturer`, `model` or `serial` attribute and no `query` method) runs in every phase on the role's `serial_number`, recorded with `identity_source: config`. If the role declares a model or serial number, the run warns `dmm: could not query instrument identity, so the declared model / serial number was not verified`.

A mocked role is not checked. Each real role writes one `IdentityVerified` event with what was expected (empty when the role declares nothing, or the instrument reports no identity) and what the instrument reported.

Two real roles of the same model (from their definitions, including a fixture's built-in instruments) need a `resource_name` or a `serial_number` each, so the check can tell them apart; without one, the session stops at start with a configuration error naming both roles. This duplicate check skips roles with `mock: true`, roles without a `definition:`, and sessions run with `--mock-instruments`.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `driver 'drivers.psu.PSU' could not be loaded` error at start, or from `testerkit validate` | The `driver:` path (on the role or its definition) does not import: the file or package is not there, or the class name is wrong. The error also gives Python's own import message. | Verify the full import path in `driver:`. For a class from a library, install the library, e.g. `pip install pymeasure` (or `uv add pymeasure`), and check that it has that class. |
| Instrument not responding / timeout | PyVISA can't reach the instrument | Verify resource string with `testerkit discover`. Check network / GPIB cables. |
| `is not the one the role declares` error at connect | The instrument that answered reports a different model or serial number than the role's definition or `serial_number:` | Point the role's `resource_name` at the right instrument, or correct the definition's `model:` / the role's `serial_number:`. See [Identity Check](#identity-check). |
| `did not answer when asked for its identity` | The driver can report an identity and asking it raised an error or timed out. Stops the run outside `development`; a warning in `development` | Check the address, the cabling and that the instrument is on. See [Identity Check](#identity-check). |
| `has no driver and no resource_name` error at start, or from `testerkit validate` | The station role names neither a `driver:` (on the role or its definition) nor a `resource_name:`, so there is nothing to connect | Set `resource_name:` or `driver:` on the role or its definition, or mark the role `mock: true`. |
| `CALIBRATION EXPIRED` warning | `cal_due` has passed in the instrument asset YAML | Update the asset's `cal_due`, or accept the warning for development. |
| No `CALIBRATION EXPIRED` warning although the asset's date has passed | The asset was not found. The role has no `definition:`, the instrument reports no serial and the role has no `serial_number:`, the asset's `instrument:` names another definition, its `serial_number` differs from what the instrument reports, or the role is mocked | Run `testerkit station check`: `calibration none` means no asset with a calibration date matched. Make `instrument:` the role's `definition:` (or one it builds on with `base:`) and `serial_number:` the instrument's serial, quoted. |
| `the run does not start` ... `mock instruments are on` with `--test-phase=validation` | Every phase except `development` needs real hardware, including a single role with `mock: true` | Drop the mock setting and run on the bench, or run in `development`. A profile that names the phase runs with mocks under `--test-phase development`. |
| Fixture `psu` not found (or any role) | Station not loaded, or role not defined | Check `--station` flag points to the right file. Verify the role exists in your station YAML. |

## Complete Example

**stations/bench_1.yaml:**
```yaml
# stations/bench_1.yaml
name: "Production Bench 1"
location: "Lab A"

instruments:
  dmm:
    type: dmm
    driver: drivers.dmm.DMM
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
  psu:
    type: psu
    driver: drivers.psu.PSU
    resource_name: "GPIB0::5::INSTR"
    mock_config:
      measure_voltage: 5.0
```

**sequences/power.yaml:**
```yaml
# sequences/power.yaml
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
    try:
        psu.enable_output()
        voltage = dmm.measure_dc_voltage()
    finally:
        psu.disable_output()    # runs even when the reading fails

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
- Writing the station from the bench with `testerkit station setup`, and checking it with `testerkit station check`
- An instrument asset records one unit's serial and calibration

## Continue

How does TesterKit know which station can test which part?

← [Step 6: Part Specifications](06-specifications.md)  |  [Step 8: Capability Matching →](08-capabilities.md)
