# 6. Describe the part

Where did 3.135 V come from? It's 3.3 V less 5%, worked out by hand from the board's spec. When the spec changes, someone has to find every number like that. In this step we write the spec down once, in a [part](../fundamentals/parts-stations-and-fixtures.md) file, and let TesterKit work out the limits.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Write the part file

```yaml
# parts/power_board.yaml
name: "5 V to 3.3 V power board"
revision: "A"

pins:
  VIN: {designator: "J1.1", type: power}
  VOUT: {designator: "J1.3", type: power}

characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}
  input_current:
    direction: input
    function: dc_current
    unit: A
    pins: [VIN]
    bands:
      - value: 0.12
        accuracy: {pct_reading: 50}
```

A **characteristic** is something the board promises: a value, how far off it may be, and the pin where you measure it. The spec also gives an input current, 0.12 A give or take 50%, so we can finally judge that one too.

| Key | What it says |
|---|---|
| `designator` | Where the pin is on the board |
| `direction` | `output` comes out of the board, `input` goes into it |
| `function` | What kind of quantity it is, such as `dc_voltage` |
| `bands` | The promised values. One entry is enough unless the promise changes with conditions |
| `pct_reading` | The tolerance, as a percentage of the value |

## Let the limits come from the part

Remove `limits:` from the sequence:

```yaml
# sequences/power_board.yaml
steps:
  - name: output_voltage
    test: tests/test_power_board.py::test_output_voltage
    sweeps:
      - vin: [4.5, 5.0, 5.5]
  - name: input_current
    test: tests/test_power_board.py::test_input_current
```

And change `measure` to `verify` for the current:

```python
# tests/test_power_board.py
def test_output_voltage(vin, psu, dmm, verify):
    psu.set_voltage(vin)
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage())


def test_input_current(psu, verify):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("input_current", psu.measure_current())
```

The names do the work. `verify("output_voltage", …)` has no limit of its own and the sequence has none either, so TesterKit uses the characteristic called `output_voltage`.

```bash
pytest -v --uut-serial PB-0001
```

```text
part:  power_board   (the only part definition)
sequence:  power_board   (default_sequence)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 25%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 50%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 75%]
sequences/power_board.yaml::input_current PASSED                         [100%]
4 passed in 0.20s
```

## Check the limits it used

You shouldn't have to take that on trust. Export the run and look:

```bash
testerkit export <run_id> -f csv
```

Exported files don't belong in version control. Add this line to `.gitignore`:

```gitignore
exports/
```

The file in `exports/csv/` has one row per reading. These are the columns that matter here:

```text
step_name       measurement_name  value  limit_low  limit_high  outcome  characteristic
output_voltage  output_voltage    3.31   3.135      3.465       passed   output_voltage
output_voltage  output_voltage    3.31   3.135      3.465       passed   output_voltage
output_voltage  output_voltage    3.31   3.135      3.465       passed   output_voltage
input_current   input_current     0.12   0.06       0.18        passed   input_current
```

Same limits as before, and each reading now says which promise it checks.

> **A limit equal to the spec leaves no margin.** If the meter reads a little high, a board just below 3.135 V passes. That's fine for our simulated board. For a real one, read [Where a limit comes from](../fundamentals/where-a-limit-comes-from.md#the-promise-and-the-test).

If a limit has to differ from the spec, put it back in the sequence. A limit there wins over the part. For tighter limits in production, see [Limits from a part spec](../build-tests/limits-from-a-part-spec.md).

## Next

The part is described and the bench isn't. Next we'll [connect real instruments](7-connect-real-instruments.md).

WAITS: part shape. `bands:` with `accuracy:` becomes `nominal` and `tolerance_pct` on the characteristic.
