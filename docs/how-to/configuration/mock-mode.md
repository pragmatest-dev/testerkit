# Mock mode

Run your whole suite on a laptop with no instruments connected — `pytest` passes anywhere. TesterKit substitutes a stand-in for each instrument, so your test code is identical to the real-hardware path.

## Quick start

Pass `--mock-instruments` to substitute stand-ins for every real driver the active station declares:

```bash
pytest tests/ --station=bench_1 --mock-instruments --uut-serial=SIM001
```

Or set the env var:

```bash
export TESTERKIT_MOCK_INSTRUMENTS=1
pytest tests/ --station=bench_1 --uut-serial=SIM001
```

Or set `mock_instruments: true` in your project's `testerkit.yaml` so every run mocks by default; override per-run with `--no-mock-instruments`.

A project made with `testerkit init <name> --tier bench` already has `mock_instruments: true` and one station, `stations/starter.yaml`, so a bare `pytest` mocks it. The pytest header names the station and the rule that chose it:

```cli
$ pytest
testerkit: results → data (local — remove data_dir from testerkit.yaml for global storage)
station:  starter   (the only station definition)
sequence:  example   (default_sequence)
...
sequences/example.yaml::output_voltage[vin=3.3] PASSED                   [ 33%]
sequences/example.yaml::output_voltage[vin=5.0] PASSED                   [ 66%]
sequences/example.yaml::output_voltage[vin=5.5] PASSED                   [100%]
```

With more than one station file and no `--station`, no `default_station` and no `hostname:` match, the run stops before any test with `station: 2 station definitions found (...) and nothing selects one`. [Stations → How one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen) lists the rules.

Take the [`mock_instruments`](../../reference/pytest/fixtures.md#mock_instruments--session) fixture inside a test if you need to branch:

```python
@pytest.fixture
def my_setup(mock_instruments):
    if mock_instruments:
        yield {"mode": "mock"}
    else:
        yield {"mode": "hardware"}
```

All four sources are checked in this priority order — first match wins:

1. `--mock-instruments` / `--no-mock-instruments` CLI flag (either explicit flag wins).
2. `TESTERKIT_MOCK_INSTRUMENTS=1` env var.
3. `testerkit.yaml: mock_instruments:` project default.
4. `False` if nothing else set.

## Give a mock a value — station `mock_config:`

Every stand-in method is a silent no-op returning `None` unless you configure it. Set default return values in the station YAML under `mock_config:`. Keys are **method names on the driver class**, not signal names:

```yaml
# stations/bench_1.yaml
name: "Production Bench 1"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.keysight.Keysight34461A
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
      measure_current: 0.1
      measure_resistance: 1000

  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
    mock_config:
      measure_voltage: 5.0
      measure_current: 0.5
```

> **Typo warning.** A typo in a `mock_config` key is not an error — TesterKit cannot know that `measure_dc_voltge` is not a real method, so the stand-in silently returns `None`. That `None` usually surfaces downstream as an `ERRORED` row when the value is cast to a number. If a mocked reading comes back `None`, check the key spelling against the driver's method names first. Use `voltage:` and nothing happens — the real driver has no `voltage()` method; it has `measure_dc_voltage()` (DMM), `measure_voltage()` (PSU/ELoad), `set_voltage()`, etc.

`mock_config:` applies for the entire session. For per-test and per-call overrides, see the layers below.

### Noisy readings — `{nominal, sigma}`

A constant return value produces no spread in distribution or Cpk views. To make a mocked reading vary, give it a noise spec instead of a scalar:

```yaml
# stations/bench_01.yaml (under instruments.dmm:)
    mock_config:
      measure_dc_voltage: {nominal: 3.31, sigma: 0.02}   # gauss(3.31, 0.02) each read
      measure_current:    {nominal: 0.042, sigma: 0.003}
```

Each call returns a fresh `random.gauss(nominal, sigma)` draw, so repeated runs produce a real distribution — some inside the limit, some outside if `sigma` is wide enough relative to the spec. A dict is read as a noise spec when it has a `nominal` key; without one it is the SCPI-style arg-to-return lookup below.

## The three mock layers

Mock values come from three places, applied in order. They are not a priority chain — each layer adds or overrides on top of the previous one.

| Where you set it | When it applies | Use it when |
|---|---|---|
| Station YAML `mock_config:` | Session start — every test sees it | You want a station-wide default for the role |
| A sequence step's `mocks:` or `@pytest.mark.testerkit_mocks([...])` | Per-test setup, torn down after | One test needs different readings than the station default |
| `mocker.patch.object(...)` in the test body | Per-call, inside one test only | Per-vector values, or raising exceptions — requires `pytest-mock` |

### Layer ② — Step `mocks:` (the `testerkit_mocks` marker)

Per-test overrides written on a step of a sequence file, or inline via `@pytest.mark.testerkit_mocks([...])`. The step form is the YAML serialization of the marker; both feed the same [`testerkit_mocks`](../../reference/pytest/markers.md#testerkit_mocks) pipeline.

Each entry is a `target:` plus any kwargs `unittest.mock.patch.object` accepts:

| Field | Effect |
|---|---|
| `target` | `<fixture_name>.<attr>` — the per-role auto-fixture (e.g. `dmm`) plus the method/property to patch. Required. |
| `return_value` | Constant return value for every call. |
| `side_effect` | A callable, an iterable (yields one value per call), or — only when constructed in Python code — an exception class to raise. |
| `wraps` | Pass-through to the underlying object (record calls without overriding return value). |
| `spec` / `spec_set` / `autospec` / `new_callable` | Forwarded verbatim to `patch.object`. |

`mocks:` at the top of a [sequence](../execution/sequences.md) is the default for every step. A step's own `mocks:` replace that list whole for the step:

```yaml
# sequences/power.yaml
# Sequence-level: every step uses these unless it states its own
mocks:
  - target: dmm.measure_dc_voltage
    return_value: 3.31

steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage    # uses the 3.31 default

  - name: output_voltage_high
    test: tests/test_power.py::test_output_voltage
    mocks:                                            # replaces the sequence list for this step
      - target: dmm.measure_dc_voltage
        return_value: 3.32
      - target: psu.measure_current
        return_value: 0.5
```

A `mocks:` stated by the step, or by the sequence's top level, replaces the `testerkit_mocks` marker on the step's test; when neither states it, the marker stays in force. A step's `mocks:` list is not merged by `target`: list every target the step needs. Profile `mocks:` apply to bare `pytest` runs, not to sequence steps.

#### `side_effect`: sequence of values

Yields one value per call:

```yaml
# sequences/power.yaml
steps:
  - name: settling
    test: tests/test_power.py::test_settling
    mocks:
      - target: dmm.measure_dc_voltage
        side_effect: [3.1, 3.2, 3.28, 3.3, 3.3]   # one value per call
```

#### `side_effect`: raise an exception

YAML cannot carry a Python exception class — a string like `"pyvisa.errors.VisaIOError"` would be passed verbatim and used as a return value, not raised. To raise an exception, use the test-body layer instead (see below).

### Layer ③ — Test-body patches via `mocker`

For per-vector decisions or exception-raising side effects, patch inside the test body using `pytest-mock`'s `mocker` fixture. `pytest-mock` is not bundled with TesterKit — add it before using `mocker`:

```bash
pip install pytest-mock
```

```python
import pytest

def test_load_regulation(load, dmm, verify, mocker):
    # decide the value based on the active vector
    expected = {0.1: 3.32, 0.5: 3.30, 0.8: 3.28}[load]
    mocker.patch.object(dmm, "measure_dc_voltage", return_value=expected)
    verify("output_voltage", dmm.measure_dc_voltage())
```

Pair with a step sweep so pytest parametrizes the test:

```yaml
# sequences/power.yaml
steps:
  - name: load_regulation
    test: tests/test_power.py::test_load_regulation
    sweeps:
      - {load: [0.1, 0.5, 0.8]}
```

`mocker.patch.object` runs after step / marker mocks are installed, so it layers on top of them.

This is also the path for callable values — useful for SCPI-style mocks that need to respond differently to different commands:

```python
def test_idn_and_measure(dmm, mocker):
    mocker.patch.object(dmm, "query", new=lambda cmd: {
        "*IDN?":      "Vendor,Model,SN001,1.0",
        "MEAS:VOLT?": "3.31",
        "MEAS:CURR?": "0.10",
    }.get(cmd, ""))
```

Station `mock_config:` is YAML, so it takes constants, `{nominal, sigma}` noise specs and SCPI-style lookup dicts, but never a callable. Callables belong in `mocker.patch.object` (or Python code).

## Per-instrument mock on real stations

Mock one instrument while keeping others on real hardware. Set `mock: true` on the instrument's station entry. With `mock: true`, the entry does not need `driver:` or `resource_name:` — the validator skips both requirements when the instrument is declared as a mock:

```yaml
# stations/mixed_bench.yaml
name: "Mixed Mode Bench"

instruments:
  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "GPIB0::5::INSTR"
    # Real hardware

  dmm:
    type: dmm
    mock: true                     # Always mock this instrument
    mock_config:
      measure_dc_voltage: 3.3

  eload:
    type: eload
    driver: drivers.eload.MyELoad
    resource_name: "TCPIP::192.168.1.101::INSTR"
    # Real hardware
```

Run without `--mock-instruments`:

```bash
pytest tests/ --station=mixed_bench --uut-serial=SN001
```

`psu` and `eload` connect to real hardware; `dmm` is mocked. With `--mock-instruments` (or the env var, or `mock_instruments: true` in `testerkit.yaml`), every instrument is mocked regardless of per-instrument `mock:` flags — the per-instrument flag is OR'd with the session-wide flag.

Common scenarios:

- One instrument is in the cal lab — set `mock: true` on it, leave the rest real.
- Hardware-in-the-loop CI where one expensive instrument isn't available.
- Testing instrument-specific edge cases without disturbing the rest of the bench.

## CI

Mock-only CI is the canonical path for the green/red check on every PR:

```yaml
# .github/workflows/test.yml
- name: Run tests
  run: |
    pytest tests/ \
      --station=ci_station \
      --mock-instruments \
      --uut-serial=CI-TEST \
      --test-phase=development
```

Pair with a `stations/ci_station.yaml` where every instrument's `mock_config:` covers every method the tests call. If a method isn't in `mock_config:`, the stand-in returns `None`, and any downstream `float(...)` or arithmetic will fail loudly.

## Verify mocks are actually firing

Three signals to check before you trust a mock-mode result:

1. **The `mock_instruments` fixture is `True`**:
   ```python
   def test_check_mock_active(mock_instruments):
       assert mock_instruments
   ```

2. **Under a session-wide mock setting, the run record's `test_phase` is `"development"`** — a session-wide mock setting (`--mock-instruments`, `TESTERKIT_MOCK_INSTRUMENTS=1` or `mock_instruments: true` in `testerkit.yaml`) auto-demotes the phase to `development`; a `mock: true` on one role does not. Read it from the parquet row, or via:
   ```python
   from testerkit.queries import RunsQuery
   with RunsQuery() as q:
       row = q.get(run_id)
       assert row.test_phase == "development"
   ```

3. **`fixture.instrument_connected` events carry `mocked: true`** — each instrument logs whether it came up real or mocked:
   ```python
   from testerkit.queries import EventStore
   store = EventStore()
   try:
       for ev in store.events(session_id=session_id, event_type="fixture.instrument_connected"):
           print(ev["role"], ev["mocked"])
   finally:
       store.close()
   ```

## How it works

When a station instrument is mocked, TesterKit substitutes a stand-in object without creating your driver or calling `connect()`. The stand-in is not an instance of your driver class.

A stand-in answers to any name, so a `mocks:` target is checked against the driver class, which TesterKit imports for this. A name the driver certainly does not have, such as a misspelled method, errors the step. Because the driver is not created, a name is refused only when the class source shows every name an instance can have: the ones the class and its bases define, declare or set on `self`. Nothing is refused when the driver cannot be imported, or when its class or a base can add names another way (`__getattr__`, `setattr`, `__dict__`, `self` passed to other code, an unfamiliar decorator or descriptor, a compiled base class).

What the platform skips for mocked instruments:

- **`*IDN?` identity verification** — only runs against real hardware.
- **Resource locking** — mocks don't take the inter-process file lock on the resource string that real instruments take.

What still runs:

- **Calibration check.** Runs on the calibration facts the run already holds. A mocked role never looks up an asset record, so its `cal_source` is `none` and no asset calibration date warns for it; a real role's asset (found by definition and serial) warns when its `cal_due` is expired or near.
- **`test_phase` auto-demotion to `"development"`.** Only the session-wide mock setting demotes the run's `test_phase`, regardless of what `--test-phase=` requested; a run that mocks one role with `mock: true` and uses real hardware for the rest keeps the requested phase. Dashboards and queries can filter mock data out of production yield by `WHERE test_phase = 'production'`.

The station entry has no field that points at an asset file; a real role's asset is found by the instrument definition and serial number, never by role name. A mocked role looks up no asset.

## Best practices

### Match limit nominals

When a test has a limit, set the mock's return value to the limit's nominal. The test passes in mock mode and any real-hardware failure is a real failure, not a mock-config mismatch:

```yaml
# stations/bench_1.yaml (under instruments:)
instruments:
  dmm:
    type: dmm
    mock: true
    mock_config:
      measure_dc_voltage: 3.3        # matches the nominal below
```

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
```

### Use realistic values

```yaml
# stations/bench_01.yaml (under instruments.dmm:)
# Good — values you'd see on real hardware
mock_config:
  measure_dc_voltage: 3.31
  measure_current: 0.102
```

```yaml
# stations/bench_01.yaml (under instruments.dmm:)
# Bad — obvious sentinels make every test pass even when limits are wrong
mock_config:
  measure_dc_voltage: 1234
```

### Don't write per-vector values in the sequence

A sequence supports sequence-level and per-step `mocks:` entries, but not per-vector. For per-vector values, drive them from the test body via `mocker.patch.object(...)` (layer ③ above).

## See also

- [TesterKit fixtures → `mock_instruments`](../../reference/pytest/fixtures.md#mock_instruments--session) — the boolean fixture this page demonstrates
- [TesterKit markers → `testerkit_mocks`](../../reference/pytest/markers.md#testerkit_mocks) — the marker whose YAML form is a step's `mocks:`
- [Custom drivers](custom-drivers.md) — driver authoring, including the bringup-tier conftest pattern for hand-built mocks
- [Configuration reference → Station YAML](../../reference/configuration.md#station--stationsidyaml) — `mock_config:`, `mock:` field shapes
- [Limits](../execution/limits.md) — limit resolution chain (what the nominal you matched feeds into)
- [Sequences](../execution/sequences.md) — where a step's `mocks:` sit among the sequence defaults and the test's own marker
- [Profiles](../execution/profiles.md) — profile cascade rules for bare `pytest` runs, including how `mocks:` lists merge
- [Configuring stations](configuring-stations.md) — full station YAML reference
- [Writing tests](../execution/writing-tests.md) — pytest-test authoring patterns
