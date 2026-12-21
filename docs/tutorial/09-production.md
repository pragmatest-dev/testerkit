# Step 9: Production Ready

**Goal:** Build a complete production sequence with fixtures, per-step configuration, and full traceability.

## What You'll Build

A production-ready sequence with:
- Pin-to-instrument mapping (fixtures)
- Ordered test execution (the order of the steps in the sequence file)
- Per-step limits, mocks, sweeps, and retries (sequence YAML)
- Full signal traceability

## Complete Project Structure

```text
my_project/
├── parts/                       # WHAT you're testing
│   └── power_board.yaml
├── stations/                       # WHERE you test
│   └── bench_1.yaml
├── fixtures/                       # HOW parts are connected to instruments
│   └── power_board_fixture.yaml
├── sequences/                      # WHICH tests run, in what order, with what config
│   └── production.yaml
├── tests/                          # Test code
│   ├── conftest.py
│   └── test_power_board.py         # Test functions — no config in the file
└── data/                           # Run output (gitignored)
```

## The Fixture: Pin-to-Instrument Mapping

A fixture maps UUT pins to station instruments:

```yaml
# fixtures/power_board_fixture.yaml
name: "Power Board Test Fixture"
parts: [power_board]

connections:
  vin_supply:                 # the key is the connection's name
    uut_pin: VIN              # From part spec
    instrument_role: psu      # From station config
    instrument_channel: "1"

  vout_measure:
    uut_pin: VOUT
    instrument_role: dmm

  gnd_supply:
    uut_pin: GND
    instrument_role: psu
    instrument_channel: "GND"
```

## The pins Fixture

With a fixture config, you can access instruments via pin names. The [`pins`](../reference/pytest/fixtures.md#pins--session) *fixture* is a dict keyed by part-pin name returning the instrument routed to that pin by the active fixture YAML — distinct from the `pins:` block in the part YAML, which declares the pin set itself ([concepts/parts](../concepts/configuration/parts.md)):

```python
def test_output_voltage(pins, measure):
    """Access instruments by UUT pin name."""
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()

    voltage = pins["VOUT"].measure_dc_voltage()

    measure("output_voltage", voltage)
```

Run with fixture config:
```bash
pytest tests/ \
  --station=bench_1 \
  --fixture=power_board_fixture \
  --uut-serial=SN001
```

## Why Use pins Instead of instruments?

| `instruments["dmm"]` | `pins["VOUT"]` |
|---------------------|----------------|
| Station-centric | UUT-centric |
| "Use the DMM" | "Measure VOUT" |
| Changes if station changes | Stable across stations |
| No traceability | Full traceability |

The `pins` approach provides:
- **Instrument-independent** — Test code doesn't name an instrument; it names the UUT pin, and the fixture routes it
- **Portability** — Same test works on stations with different instruments
- **Traceability** — Measurements linked to UUT pins

## The Production Sequence

A sequence lists the tests a run executes, in file order. Each step gets its own row in the run, with its own limits, sweeps, mocks, and retries.

```python
# tests/test_power_board.py
def test_input_voltage(pins, verify):
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()
    verify("input_voltage", pins["VIN"].measure_voltage())


def test_output_voltage(pins, verify):
    verify("output_voltage", pins["VOUT"].measure_dc_voltage())


def test_load_sweep(pins, verify, load_percent: float):
    # load_percent is a sweep key on the step, so the test takes it as an argument
    verify("output_voltage", pins["VOUT"].measure_dc_voltage())
```

```yaml
# sequences/production.yaml
limits:                                # every step inherits these
  input_voltage:
    low: 4.5
    high: 5.5
    nominal: 5.0
    unit: V
  output_voltage:
    low: 3.135
    high: 3.465
    unit: V

mocks:                                 # default for every step
  - target: psu.measure_voltage
    return_value: 5.0
  - target: dmm.measure_dc_voltage
    return_value: 3.31

steps:
  - name: input_voltage
    test: tests/test_power_board.py::test_input_voltage
  - name: output_voltage
    test: tests/test_power_board.py::test_output_voltage
  - name: load_sweep
    test: tests/test_power_board.py::test_load_sweep
    sweeps:
      - load_percent: [0, 50, 100]
    retry:
      max_retries: 2
```

Set `default_sequence: production` in `testerkit.yaml` and bare `pytest` runs it. Top-level `limits:` and `mocks:` apply to every step. A step's `limits:` add to them by name; a step that states `mocks:` replaces the top-level mocks whole. [How-to → Sequences](../how-to/execution/sequences.md) lists every step key; [Concepts → Sequences](../concepts/execution/sequences.md) explains the layering.

## Step Features

### retry: Per-Step Retry on Failure

```yaml
# sequences/production.yaml
steps:
  - name: margin
    test: tests/test_power_board.py::test_margin
    retry:
      max_retries: 2
      delay: 0.5
      "on": [AssertionError]  # quoted: a bare on: is read as a boolean; retries only failures matching this pattern
```

### prompts: Operator Prompts

```yaml
# sequences/production.yaml
prompts:
  visual_inspection:
    message: "Verify LED is GREEN"
    prompt_type: confirm
    timeout_seconds: 30
```

Put `prompts:` at the top of the sequence file or under a step. Reference the prompt from the test via the [`prompt()`](../reference/pytest/fixtures.md#prompt--function) fixture (TesterKit's operator-prompt helper for paused interactions).

### Ordering

Steps run in the order they are listed in the sequence file. Reorder the list to reorder the run. A pytest test class is the same idea written in Python; see [Concepts → Sequences](../concepts/execution/sequences.md#classes-are-sequences-written-in-code).

## Complete Example

**parts/power_board.yaml:**
```yaml
# parts/power_board.yaml
name: "5V to 3.3V Converter"

pins:
  VIN: {designator: "J1.1", type: power}
  VOUT: {designator: "J1.3", type: signal}
  GND: {designator: "J1.2", type: ground}

characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}
```

**stations/bench_1.yaml:**
```yaml
# stations/bench_1.yaml
name: "Production Bench 1"

instruments:
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
    mock_config: {measure_voltage: 5.0}
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config: {measure_dc_voltage: 3.31}
```

**fixtures/power_board_fixture.yaml:**
```yaml
# fixtures/power_board_fixture.yaml
parts: [power_board]

connections:
  vin_supply:
    uut_pin: VIN
    instrument_role: psu
  vout_measure:
    uut_pin: VOUT
    instrument_role: dmm
```

**sequences/production.yaml** (both `verify` calls need a limit):
```yaml
# sequences/production.yaml
limits:
  input_voltage: {low: 4.5, high: 5.5, nominal: 5.0, unit: V}
  output_voltage: {low: 3.135, high: 3.465, unit: V}

steps:
  - name: input_voltage
    test: tests/test_power_board.py::test_input_voltage
  - name: output_voltage
    test: tests/test_power_board.py::test_output_voltage
```

**tests/test_power_board.py:**
```python
def test_input_voltage(pins, verify):
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()
    verify("input_voltage", pins["VIN"].measure_voltage())


def test_output_voltage(pins, verify):
    verify("output_voltage", pins["VOUT"].measure_dc_voltage())
```

## Running Production Tests

A project scaffolded with `testerkit init` already holds `parts/example_part.yaml`. With a second part file beside it, a run cannot pick the part and stops with `ERROR: part: 2 part definitions found (example_part, power_board) and nothing selects one`, so add `--uut-part-number=power_board` to each command below (or delete the example part).

```bash
pytest --sequence production \
  --station=bench_1 \
  --fixture=power_board_fixture \
  --uut-part-number=power_board \
  --uut-serial=SN12345 \
  --operator="Jane Doe" \
  -v
```

With simulation:
```bash
pytest --sequence production \
  --station=bench_1 \
  --fixture=power_board_fixture \
  --uut-part-number=power_board \
  --mock-instruments \
  --uut-serial=SIM001 \
  -v
```

## Requiring More of a Production Run

A run's phase says how far its data can be trusted. Until now every run was `development`, which asks little of a run. To hold production runs to a higher standard, add what a production run requires to `testerkit.yaml`:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
    require:
      - unit_serial_recorded         # each unit's serial is known
      - fixture_serial_recorded      # a serialized fixture's serial is known
      - instruments_in_calibration   # every real instrument is in calibration
      - measurements_linked_to_spec  # every measurement names a characteristic or a pin
      - verify_limit_configured      # every verify() has a limit
      - required_inputs_recorded     # every declared required input is recorded
```

A list you write replaces the built-in one for that phase, so write every requirement you want. [Phase requirements](../reference/configuration.md#phase-requirements) lists the seven and each phase's defaults.

Start a production run with `--test-phase=production` (or a profile that sets `test_phase: production`). The start banner lists every requirement in force with the `testerkit.yaml` line that turned it on:

```text
testerkit: requires unit_serial_recorded (testerkit.yaml:12)
testerkit: requires instruments_in_calibration (testerkit.yaml:14)
```

The line numbers are those of your own file, and a further line names any built-in requirement your list leaves out. A run only counts as production when its data can be trusted. With `--mock-instruments`, `--auto-confirm`, uncommitted changes or no git, the run is stamped `development` whatever you asked for, and `development`'s requirements apply instead of production's (by default only `verify_limit_configured`). That is why a production run on a simulated bench still works: it runs as `development`.

What each requirement does on a real production run:

- **Serials.** With `--uut-serial` (or `TESTERKIT_UUT_SERIAL`) given, or a serial the unit's driver reports, nothing is asked; the default `UUT001` is not a serial. A fixture that is not `serialized: true` is never asked for one. Otherwise the operator is asked for it before step 1. A serial the unit reports must agree with one you also give. A `serialized: true` fixture whose own driver reports a serial is handled the same way: it is connected at session start, and a serial it reports needs no prompt. That one connection is kept: the instrument fixture hands it to the steps, and it is closed when the session ends.
- **Operator.** `--operator` wins. Without it, an `operator_id` key under `required_inputs:` is asked (and `--operator-id` or `TESTERKIT_OPERATOR_ID` answers it); without that, the run records the OS login user. List `operator_id` in `required_inputs:` when a production run must name a real person.
- **Calibration.** Every real instrument the selected tests take (mocked ones are skipped) is connected before step 1. The session stops before the first step, listing each instrument with its reason, when one has no calibration record, is past due, reports a date that disagrees with its record, or has no identity (neither reported by the instrument nor pinned by a `serial_number` on the station role). A date the instrument reports about itself is not a record. Record the due date on the instrument's asset with `testerkit asset cal <asset> --due YYYY-MM-DD`. A phase that does not require calibration only warns about each of those findings.
- **Spec links and limits.** With a part in use, a test whose measurements name no characteristic or pin fails its step, and a `verify` with no limit ends its step `ERRORED`. The message names the measurement and says how to fix it.

When a prompt asks for a value you have answered before, such as a lot number from `required_inputs` or a part number, it offers the last three, newest first: a hint at the terminal, an editable dropdown in an operator UI input dialog, and the first entries of a choice list. You always pick or type; pressing Enter on an empty answer takes nothing. They are kept per checkout in `.testerkit/local.yaml`, which TesterKit keeps out of git with its own `.gitignore`, and never for a serial.

## Viewing Results

### CLI

```bash
testerkit runs                    # List recent runs
testerkit show <run_id>           # Show run details
```

### Operator UI

```bash
testerkit serve
# Open http://localhost:8000
```

### Programmatic

```python
import duckdb

# Each run stores its measurements as a list per row; expand them into one row each.
rows = duckdb.sql("""
    SELECT m.name, m.value, m.unit
    FROM read_parquet('data/runs/**/*.parquet', union_by_name=true),
         UNNEST(measurements) AS t(m)
    WHERE record_type IN ('step', 'vector')
""").fetchall()
for name, value, unit in rows:
    print(f"{name}: {value} {unit}")
```

## Full Traceability

Every measurement now traces back through the chain:

```text
Measurement: output_voltage = 3.31V PASS
    ↓
UUT Pin: VOUT (from fixture)
    ↓
Fixture connection: vout_measure
    ↓
Instrument: dmm
    ↓
Station: bench_1
    ↓
Limit: 3.135-3.465V
    ↓
Spec: output_voltage @ tolerance=5%
```

## What You've Built

| Component | File | Purpose |
|-----------|------|---------|
| Part spec | `parts/power_board.yaml` | What to test |
| Station | `stations/bench_1.yaml` | Where to test |
| Fixture | `fixtures/power_board_fixture.yaml` | Pin-to-instrument mapping |
| Tests | `tests/test_power_board.py` | Test functions, no config in the file |
| Sequence | `sequences/production.yaml` | Steps in run order; limits, sweeps, mocks, retries per step |

## What You Learned

- Fixture configuration for pin-to-instrument mapping
- The `pins` fixture for UUT-centric testing
- A sequence file as the unit of ordered execution
- Per-step limits, sweeps, mocks, and retries in sequence YAML
- Full traceability from spec to measurement

## Sharing data across projects: `testerkit data promote`

`testerkit init --starter` ships your project with a `data_dir: data` override in `testerkit.yaml`. Runs land in the project-local `data/` folder so your tutorial and mock-instrument runs stay out of the shared global store other projects use.

When you're ready to share data across projects and benches — typically once you have real hardware wired up and you want operator-UI access from any directory — run:

```bash
testerkit data promote
```

This:

- Walks your project-local `data/` folder: runs (both those pytest saved and those saved through the Python client), events, channels and files
- **Skips** runs that match starter sentinels (`part_definition: example_part`, `station_definition: starter`, etc.) — the throwaway scaffolding you ran while learning
- **Skips** channel, file and event data that only those starter runs reference
- **Leaves behind** any run this version of TesterKit cannot read (an older or newer data format, or a damaged file), with the data only those runs use, and prints how many and why
- Copies the rest into the global store, including data no run references (`~/.local/share/testerkit/data/` on Linux; platformdirs equivalents on Mac/Windows), and rebuilds the global store's indexes on their next use
- Removes the `data_dir:` override from your `testerkit.yaml` so future runs go straight to the global store

Add `--dry-run` to preview without writing. Add `--include-starter` to bring the scaffolding runs along too if you happened to capture something worth keeping.

Promote copies and never deletes: the local `data/` directory stays in place. Promote runs once. Afterwards `data_dir:` is gone from `testerkit.yaml`, so the project already uses the global store and running it again stops with "nothing to promote". To bring the skipped starter runs in later, run `testerkit data import data`, which copies the whole folder (it skips what the global store already has). Import does not copy the source's upload records; after a promote or an import, the next `testerkit forward` pass checks every date folder and sends only what the global store's own records do not hold.

If promote left runs behind because this version could not read them, its closing message names the folder and keeps the folder in place: once a TesterKit version can read those runs, `testerkit data import <folder>` brings them in, along with the starter runs. When no run was left behind, promote prints the folder to remove once you have checked the global store.

## Congratulations!

You've completed the tutorial. You now have a foundation for production hardware testing with TesterKit.

← [Step 8: Capability Matching](08-capabilities.md)  |  [Step 10: Live Monitoring →](10-live-monitoring.md)

## Next Steps

- [API Reference](../reference/runtime/api.md) — MCP tools and HTTP endpoints
- [Configuration Reference](../reference/configuration.md) — All YAML options
- [TesterKit fixtures](../reference/pytest/fixtures.md) — every fixture the pytest plugin provides
- [TesterKit markers](../reference/pytest/markers.md) — the `testerkit_*` markers; each has a same-named field on a sequence step
- [pytest-native Reference](../reference/overview/pytest-native.md) — how TesterKit tests use pytest's own collection / fixtures / markers
- [Test Harness Integration](../integration/runtime/harness.md) — Advanced patterns
