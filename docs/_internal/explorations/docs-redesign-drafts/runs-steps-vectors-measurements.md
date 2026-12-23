# Runs, steps, vectors and measurements

Every result has the same four levels. Knowing them helps you find a reading, and choose names you won't regret.

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter.

| Level | What it is | Example |
|---|---|---|
| **Run** | One unit tested once, from start to end | PB-0001 at 09:34 |
| **Step** | One named use of a test in that run | `test_rail` |
| **Vector** | One set of conditions in a step | `vin` = 4.5 V |
| **Measurement** | One named reading, with its limit | `v_rail` = 3.12 V |

## See them in a run

This test measures one rail at three input voltages:

```python
# tests/test_board.py
import pytest


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_rail(vin, psu, dmm, verify):
    psu.set_voltage(vin)
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})


def test_input_current(psu, verify):
    psu.set_voltage(5.0)
    verify("i_in", psu.measure_current(), limit={"high": 0.25, "unit": "A"})
```

`testerkit show` lists the result:

```text
  UUT Serial: PB-0001
  Outcome: failed
  Steps: 2
  Measurements: 4 (1 failed)

Step Results:
   0. test_rail: failed (3 measurements)
   1. test_input_current: passed (1 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  v_rail: 3.12 V [failed]  limit 3.2 to 3.4  at vin=4.5
  i_in: 0.18 A [passed]  limit <= 0.25
```

One run, two steps. `test_rail` has three vectors with one measurement each. `test_input_current` has no [sweep](../build-tests/sweeps.md), so it has one measurement and no conditions.

pytest counts differently: it says "1 failed, 3 passed", because it runs each vector as a test of its own.

## How an outcome travels up

One bad reading fails its vector, the vector fails the step, and the step fails the run. Here, 4.5 V alone made PB-0001 a failed unit. [Outcomes](outcomes.md) has the full order.

## What makes a new one

| You do this | You get |
|---|---|
| Run `pytest` again on the same unit | A new run. The old one stays. |
| Add a test, or a step in a [sequence](../build-tests/sequences.md) | A new step |
| Add a value to a sweep | A new vector in the same step |
| Call [`verify` or `measure`](../build-tests/record-a-value.md) with another name | A new measurement |
| Add a [retry](../build-tests/retries.md) | Another attempt at the same step or vector. Every attempt is saved. |

## A name is an identity

TesterKit has no hidden number for a step or a measurement. The name is how it knows that today's `v_rail` is the same reading as last month's.

**If you rename it, [its history starts again](what-makes-results-comparable.md#the-same-measurement).** Trends, Ppk and comparisons treat `rail_3v3` as a new measurement, and the old readings stay under `v_rail`. Yield doesn't change, because it counts units and not readings. Renaming a **sequence** does restart yield: every unit then has a first run again.

The step's name is the test function's name, or in a sequence the step's `name`. So:

- **Choose names for what they measure,** such as `v_rail` or `i_idle`. A name like `test_3` stops making sense when you add a test.
- **Leave [the condition](what-makes-results-comparable.md#the-same-conditions) out of the name.** Use `v_rail` with a sweep over `vin`, not `v_rail_4v5` and `v_rail_5v0`. Then you can chart one reading against the input voltage.
- **Changing a limit is safe.** [Old readings keep theirs](what-makes-results-comparable.md#a-new-limit-doesnt-rejudge-old-results).

## Good to know

- **Give each test function its own name, also across files.** In a run without a sequence, two files that both have a `test_same` are saved as one step holding the readings of both.
- **Skipped steps are saved too,** as skipped, so you can tell "not tested" from "not there".
- **Several units at once give several runs,** one for each unit. See [Sessions and runs](sessions-and-runs.md).

## Next

[Where your data goes](where-your-data-goes.md) shows the files behind a run.
