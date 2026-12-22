# 1. Measure a rail and judge it

In this series we take one power board from its first measurement to a production run. The board turns 5 V into 3.3 V. You don't need any hardware: the board is simulated, and the code around it is what you'd write for a real one.

In this step we measure the 3.3 V output, check it against a limit and see the result saved.

## Create the project

If you haven't installed TesterKit yet, do the [Quickstart](../get-started/quickstart.md) first. Then create a project and remove its example test, because we'll write our own:

```bash
testerkit init power_board --tier bringup
cd power_board
```

Delete `tests/test_example.py`.

## Write the test

```python
# tests/test_power_board.py
def test_output_voltage(psu, dmm, verify):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage(), limit={"low": 3.135, "high": 3.465, "unit": "V"})


def test_input_current(psu, measure):
    psu.set_voltage(5.0)
    psu.enable_output()
    measure("input_current", psu.measure_current(), unit="A")
```

The names in brackets are how a test asks for what it needs:

| Name | What you get | Where it comes from |
|---|---|---|
| `psu`, `dmm` | A power supply and a meter | `tests/conftest.py`, where they return fixed values for now |
| `verify` | Records a reading and judges it against a limit | TesterKit |
| `measure` | Records a reading without judging it | TesterKit |

We judge the output voltage because we know its limit: 3.3 V, give or take 5%. We only record the input current, because we haven't decided what's acceptable yet.

## Run it

Give the run your board's serial number, so you can find its results later:

```bash
pytest -v --uut-serial PB-0001
```

```text
tests/test_power_board.py::test_output_voltage PASSED                    [ 50%]
tests/test_power_board.py::test_input_current PASSED                     [100%]
2 passed in 0.09s
```

## See what was saved

```bash
testerkit runs
```

Each row is one run. We've left out a few columns here:

```text
Run ID     Started            UUT Serial   Outcome
7cff8871   2026-12-22 10:06   PB-0001      passed
```

Use the ID from your own list to open the run:

```bash
testerkit show <run_id>
```

```text
  UUT Serial: PB-0001
  Outcome: passed
Step Results:
   0. test_output_voltage: passed (1 measurements)
   1. test_input_current: done (1 measurements)
Measurements:
  output_voltage: 3.3 V [passed]
  input_current: 0.1 A [done]
```

The voltage **passed**. The current says **done**, which means it was recorded and nobody judged it.

## Next

A test that always passes hasn't proved much. Next we'll [watch it fail](2-watch-it-fail.md).
