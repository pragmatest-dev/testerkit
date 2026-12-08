# Measurement Traceability

Every measurement TesterKit records carries a fixed set of traceability fields. The platform stamps them automatically — you don't add them by hand unless you're passing raw values without using the `verify` fixture or a fixture connection.

## What gets recorded

### Per-measurement fields

These fields attach to each individual measurement. They come from the `verify` / `measure` call site, the active fixture connection, and the station config.

| Field | Description | Example |
|-------|-------------|---------|
| `measurement_name` | Name passed to `verify` / `measure` | `"output_voltage"` |
| `measurement_value` | Numeric result | `3.312` |
| `measurement_unit` | Unit string | `"V"` |
| `measurement_outcome` | Pass / fail verdict | `"passed"` |
| `uut_pin` | UUT pin the measurement was taken at. Direct `pins[...]` access records the part pin's physical name; iterating `connections` records the connection's `uut_pin` key. | `"J1.3"`, `"TP_VOUT"` |
| `instrument_role` | Station role name of the instrument, from the pin's fixture connection | `"dmm"`, `"dmm_main"` |
| `instrument_channel` | Channel on the instrument, from the pin's fixture connection | `"CH1"`, `"ai0"` |
| `fixture_connection` | Fixture connection name, from the pin's fixture connection | `"VOUT"`, `"VIN_SENSE"` |
| `characteristic` | Part-spec characteristic key | `"output_voltage"` |
| `spec_ref` | Spec reference string | `"output_voltage @ tolerance_pct=5"` |
| `limit_low` | Lower limit | `3.135` |
| `limit_high` | Upper limit | `3.465` |
| `limit_nominal` | Nominal value | `3.3` |
| `limit_comparator` | How value is compared to limits | `"GELE"` |

### Stimulus inputs and environmental readings

Values recorded with `context.configure()` (stimulus) and `context.observe()` (environmental readings) are stored in the parquet `inputs` and `outputs` nested columns. Each entry carries `name`, `value`, `unit`, and `uut_pin`. The instrument's `instrument_role` lives on the measurement row, not on each entry; its VISA address is `resource_name` on the run's `instruments` entry for that role.

Values from `configure()` land in the `inputs` lane and `observe()` in the `outputs` lane — nested columns on the measurement row. To query them flattened, see [the querying section below](#from-the-duckdb-query-api). For the full at-rest column layout, see the [Parquet schema reference](../../reference/data/parquet-schema.md).

### Run context

Every row of the `measurements` view carries the run's context fields — `uut_serial_number`, `uut_part_number`, `station_hostname`, `operator_id`, `test_phase`, `git_commit`, and others. The CSV export carries `uut_serial_number`, `station_definition`, `operator_id` and `test_phase`. These come from the run record, not from individual test functions.

## Setting traceability in tests

### Automatic (via `verify` with fixture connections)

Whenever a fixture is chosen and the measured pin has a connection, `verify` stamps `fixture_connection`, `instrument_role` and `instrument_channel` from that connection, whether the test reaches the pin through `pins[...]` or iterates `context.connections` (or the `connections` fixture) under `@pytest.mark.testerkit_characteristics`. Inside a `connections` iteration the active connection also supplies `uut_pin` (the connection's `uut_pin` key) and the connection's `net` and `instrument_terminal`; those two are not columns on the measurement row. Streams the connection's own instrument records during an iteration carry that connection's `instrument_channel` and `uut_pin`; any other stream carries neither. See [How a measurement reaches the row](../../concepts/configuration/fixtures.md#how-a-measurement-reaches-the-row). `characteristic` comes from the limit for the measurement name, which takes the loop's active characteristic. `verify` needs a limit for the name — from `limit=`, a `testerkit_limits` marker (as here), a sequence, a profile, or the part spec — or the run's phase decides what happens, see [`verify` with no limit](limits.md#verify-with-no-limit--the-phase-decides).

```python
@pytest.mark.testerkit_characteristics(["rail_3v3", "rail_5v"])
@pytest.mark.testerkit_limits(voltage={"tolerance_pct": 2.0})
def test_all_rails(self, context, dmm, verify):
    for conn in context.connections:
        verify("voltage", dmm.measure_dc_voltage())
        # uut_pin is stamped from conn; characteristic from the voltage limit
```

### How `uut_pin` and `instrument_role` are stamped

`verify` does not accept `uut_pin`, `instrument_role`, or `instrument_channel` as arguments. These fields are stamped automatically from the part-spec characteristic and the fixture connection of the pin — through `pins[...]`, or through the `@pytest.mark.testerkit_characteristics` / `@pytest.mark.testerkit_connections` iteration shown in the section above.

To control which pin and instrument appear on the measurement row, use the marker to select the right connection before calling `verify`. There is no hand-stamp path for these fields.

### Requiring every measurement to be linked to the spec

No phase requires linking by default. To make a phase refuse unlinked data, list `measurements_linked_to_spec` under that phase in `testerkit.yaml`:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
    require: [unit_serial_recorded, verify_limit_configured, measurements_linked_to_spec]
```

A list you write replaces the phase's built-in list, so repeat the built-in entries you still want (see [Phase requirements](../../reference/configuration.md#phase-requirements)). With a part in use, the check runs after each test in that phase that did not already fail or error. Each measurement of the step, whether recorded on the step or in one of its vectors, must name a `characteristic` or a `uut_pin`. When one names neither, the test fails, the step ends `FAILED`, and the message lists those measurements, the requirement with the `testerkit.yaml` line that turned it on, and the fix: give the measurement a limit with `characteristic:`, measure it on a fixture connection's pin, or take the requirement out of the phase's `require:` list. A run with no part in use is not checked, so give the run a part (`--uut-part-number` or `TESTERKIT_UUT_PART_NUMBER`, or a project with one part file) before relying on the requirement. The check applies to the run's stamped phase: mock instruments, `--auto-confirm` or uncommitted changes stamp it `development`.

### Recording stimulus conditions with `configure()`

Stamp stimulus values that aren't already sweep params using `context.configure()`. These land in the `inputs` lane on the measurement row.

```python
def test_rails(self, context, psu, dmm, verify):
    psu.set_voltage(5.0)
    actual = psu.read_voltage()
    context.configure("psu.actual_voltage", actual, unit="V")
    verify("output_voltage", dmm.measure_dc_voltage())
```

See [Read and write the test context](test-context.md) for the full `configure()` / `observe()` API.

### Run-level values

Values that belong to the whole run go on the run row's `inputs` and `outputs`, not on each measurement row:

```python
# conftest.py
import pytest

@pytest.fixture(autouse=True, scope="session")
def bench_facts(context):
    context.configure("operator_badge", "EMP-12345")
    context.configure("fixture_serial", "FIX-001")


# tests/test_power.py
def test_output(context, psu, dmm, verify):
    context.observe("ambient_temp", 23.5, unit="degC", level="run")
    psu.set_voltage(5.0)
    verify("output_voltage", dmm.measure_dc_voltage())
```

A `configure` / `observe` call in a session-scoped fixture before the first step, or with `level="run"` from anywhere, writes the run row. Parquet files carry no file-level metadata for these values. `testerkit export <run_id> -f csv` (or `json`, `hdf5`) names them. `testerkit show <run_id> -f csv` and `-f json` write a smaller report without them. `-f hdf5` needs the `testerkit[hdf5]` extra:

| Export | Run-level inputs | Run-level outputs |
|--------|------------------|-------------------|
| CSV | `run_input_<name>` column, repeated on every row | `run_output_<name>` column |
| JSON | top-level `run_inputs` object (omitted when empty) | top-level `run_outputs` object (omitted when empty) |
| HDF5 | root attribute `run_input_<name>` | root attribute `run_output_<name>` |

See [Read and write the test context](test-context.md#record-run-level-values) for the full rules.

## Comparators (IEEE 1671)

The `limit_comparator` field controls how the measured value is checked against limits.

### Range comparators

| Comparator | Pass condition |
|------------|----------------|
| `GELE` | `low <= value <= high` (default) |
| `GELT` | `low <= value < high` |
| `GTLE` | `low < value <= high` |
| `GTLT` | `low < value < high` |

### Single-bound comparators

| Comparator | Pass condition |
|------------|----------------|
| `GE` | `value >= low` |
| `GT` | `value > low` |
| `LE` | `value <= high` |
| `LT` | `value < high` |

### Equality comparators

| Comparator | Pass condition |
|------------|----------------|
| `EQ` | `value == nominal` |
| `NE` | `value != nominal` |

Set the comparator in the [sequence](sequences.md) alongside the limit:

```yaml
# sequences/power.yaml
steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage
    limits:
      output_voltage:
        low: 3.135
        high: 3.465
        nominal: 3.3
        comparator: GELE
        unit: V

  - name: minimum_current
    test: tests/test_power.py::test_minimum_current
    limits:
      load_current:
        low: 0.1
        comparator: GE
        unit: A
```

## Querying traceable results

### From the CSV export

`testerkit export <run_id> -f csv` writes `exports/csv/<first 8 characters of run_id>.csv`, one row per measurement with fixed columns plus dynamic `input_{name}` and `output_{name}` columns from `context.configure()` and `context.observe()`.

```python
import pandas as pd

df = pd.read_csv("exports/csv/abc12345.csv")

# Filter by UUT pin
j1_3 = df[df["uut_pin"] == "J1.3"]

# Filter by instrument
dmm_rows = df[df["instrument_role"] == "dmm_main"]

# Find failures at a specific stimulus condition
# (assuming you recorded vin via context.configure("vin", ...))
failures = df[(df["outcome"] == "failed") & (df["input_vin"] == 12.0)]
```

Key CSV columns: `run_id`, `step_index`, `vector_index`, `retry`, `measurement_name`, `value`, `unit`, `outcome`, `uut_pin`, `instrument_role`, `spec_ref`, `characteristic`, `limit_low`, `limit_high`, `limit_nominal`, `limit_comparator`, `uut_serial_number`, `station_definition`, `step_name`. Dynamic inputs appear as `input_{name}` and dynamic outputs as `output_{name}`.

The CSV export drops the `measurement_` prefix relative to the DuckDB column names: `measurement_outcome` in DuckDB becomes `outcome` in CSV, and `measurement_value` becomes `value`.

### From the DuckDB query API

For cross-run analytics, use `MeasurementsQuery`. The `measurements` view exposes fixed columns (`measurement_name`, `measurement_value`, `measurement_outcome`, `uut_pin`, `instrument_role`, etc.) directly. Input and output fields from `configure()` and `observe()` are accessed via `FieldRef`:

```python
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.measurement_facets import FieldRef, FilterSet

with MeasurementsQuery() as q:
    # Yield summary by part
    rows = q.yield_summary(part="PN-123", period="week")

    # Ppk for a specific measurement
    ppk_rows = q.ppk(field="output_voltage", part="PN-123")

    # Parametric: output_voltage vs vin (input) across runs
    points = q.parametric(
        y=FieldRef.measurement("output_voltage"),
        x=FieldRef.input("vin"),
    )
```

`FieldRef.input("vin")` selects values recorded via `context.configure("vin", ...)`. `FieldRef.output("temp")` selects values recorded via `context.observe("temp", ...)`. `FieldRef.measurement("output_voltage")` selects a named measurement's value column.

### Direct DuckDB (advanced)

For ad-hoc queries, the `measurements` view in the DuckDB index carries the full flattened measurement fact (backed by `measurements_materialized`, joined with `runs` for UUT/station/part identity, plus the in-flight overlay). Dynamic inputs and outputs are in two separate tables, `inputs` and `outputs` (the table name IS the role — no `role` column) — a list of name/value/unit entries per row, one row per (vector, name). See the [Parquet schema reference](../../reference/data/parquet-schema.md) for exact column and join-key names.

```sql
-- All failed measurements with their UUT pin and instrument
SELECT
    uut_serial_number,
    measurement_name,
    measurement_value,
    instrument_role,
    uut_pin,
    spec_ref
FROM measurements
WHERE measurement_outcome = 'failed';

-- Measurements joined with a specific input condition (vin)
SELECT
    m.uut_serial_number,
    m.measurement_name,
    m.measurement_value,
    i.value_double AS vin
FROM measurements m
LEFT JOIN inputs i
    ON  i.run_id       = m.run_id
    AND i.step_index   = m.step_index
    AND i.vector_index = m.vector_index
    AND i.vector_retry IS NOT DISTINCT FROM m.vector_retry
    AND i.name         = 'vin'
WHERE m.measurement_outcome = 'failed';
```

> **Note:** Direct parquet queries via `read_parquet()` see the nested `inputs` / `outputs` list columns, not flat `input_vin` columns. Use the DuckDB index (`measurements` view + the `inputs`/`outputs` tables) for flat access, or use the CSV export for pandas workflows.

## The traceability chain

```mermaid
flowchart LR
    meas["Measurement row"]
    spec["Part spec\n(parts/id.yaml)"]
    pin["UUT pin definition"]
    fix["Fixture config\n(fixture.yaml)"]
    sta["Station config\n(station.yaml)"]
    res["Physical instrument\n(VISA address)"]

    meas -- spec_ref / characteristic --> spec
    meas -- uut_pin --> pin
    meas -- fixture_connection --> fix
    meas -- instrument_role --> sta
    sta -- resource --> res

    inputs["inputs lane\n(configure())"]
    outputs["outputs lane\n(observe())"]

    meas -- inputs: name / value / unit / uut_pin --> inputs
    meas -- outputs: name / value / unit / uut_pin --> outputs
```

## See also

- [Read and write the test context](test-context.md) — `configure()`, `observe()`, and how inputs and outputs land on measurement rows
- [Test limits](limits.md) — comparator shapes, condition-indexed bands
- [Spec-driven testing](spec-driven-testing.md) — `characteristic` and `spec_ref` from the part YAML
- [Parquet schema reference](../../reference/data/parquet-schema.md) — complete column definitions for the at-rest format
