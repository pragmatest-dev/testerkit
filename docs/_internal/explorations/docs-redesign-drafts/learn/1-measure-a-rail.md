# 1. Measure a rail and judge it

In this series we take one power board from its first measurement to a production run. The board turns 5 V into 3.3 V. You don't need any hardware: the board is simulated, and the code around it is what you'd write for a real one.

In this step we measure the 3.3 V output, check it against a limit and see the result saved.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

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

The file is plain Python, run by a tool called **pytest**. [pytest finds](https://docs.pytest.org/en/stable/explanation/goodpractices.html#conventions-for-python-test-discovery) every function whose name starts with `test_`, in every file under `tests/` whose name starts with `test_`. It reads the names in brackets, [prepares each one](https://docs.pytest.org/en/stable/how-to/fixtures.html#requesting-fixtures) and calls the function with them. You never call a test yourself, and the order of the names doesn't matter. If pytest is new to you, [The pytest you need](../get-started/the-pytest-you-need.md) is a short read.

These are the names we asked for:

| Name | What you get | Where it comes from |
|---|---|---|
| `psu`, `dmm` | A power supply and a meter | `tests/conftest.py`, where they return fixed values for now |
| `verify` | Records a reading and judges it against a limit | TesterKit |
| `measure` | Records a reading without judging it | TesterKit |

We judge the output voltage because we know its limit: 3.3 V, give or take 5%. We only record the input current, because we haven't decided what's acceptable yet.

Nothing switches the supply off yet. With simulated instruments that does no harm, and we add it in [step 3](3-swap-in-your-driver.md), before a real supply is connected.

## Run it

Give the run your board's serial number, so you can find its results later. It's also how TesterKit knows that [two runs are of the same board](../fundamentals/what-makes-results-comparable.md#the-same-unit). Leave it out and the run is saved without one, and nobody can tell later which board it was:

```bash
pytest -v --uut-serial PB-0001
```

```text
tests/test_power_board.py::test_output_voltage PASSED                    [ 50%]
tests/test_power_board.py::test_input_current PASSED                     [100%]
2 passed in 0.19s
```

## See what was saved

```bash
testerkit runs
```

Each row is one run. We've left out a few columns here:

```text
Run ID         Started                    UUT Serial   Outcome
c7680e6b-46b6  2026-12-23T17:27:24-0700   PB-0001      passed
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
  output_voltage: 3.3 V [passed]  limit 3.135 to 3.465
  input_current: 0.1 A [done]
```

The results call each test a [**step**](../fundamentals/runs-steps-vectors-measurements.md). The voltage **passed**. The current says **done**, which means it was recorded and nobody judged it.

So one step passed, one is done, and the run says passed. That is worth a second look: had the current been 9 A, this run would still say passed. `measure` only writes a value down. A run can [only fail on what you asked it to judge](../fundamentals/how-far-to-trust-a-result.md#a-pass-covers-only-what-was-tested), so use `verify` as soon as you know a limit.

## Next

To see what happened between the command and the result, read [From test to result](../fundamentals/from-test-to-result.md). The [Glossary](../fundamentals/glossary.md) has every word used here.

A test that always passes hasn't proved much. Next we'll [watch it fail](2-watch-it-fail.md).

WAITS: a fix. Today, in an installed TesterKit, a step that only records readings without judging them is saved as passed, not done, and so is a run of nothing but such steps. Here `test_input_current` says passed, so the text under "See what was saved" isn't true yet.
