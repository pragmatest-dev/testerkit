# 2. Saved measurements

You save each reading with its limit, then see what a failure and an error look like. You need the project from [lesson 1](plain-test.md). The instruments are still [mocks](../../stations/mocks.md).

## Starting point

Four tests pass, and nobody can look up what they measured. If a board fails, the reading is only in the output on the screen.

## verify

`verify` is a pytest fixture from TesterKit. Take it as an argument, and use it in place of `assert`:

```python
# tests/test_board.py
import time

import pytest

I_IN = {"high": 0.1, "unit": "A"}
V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_input_current(supply, verify):
    supply.set_voltage(5.0)
    supply.enable_output()
    time.sleep(0.5)  # until the board has settled
    verify("i_in", supply.measure_current(), limit=I_IN)


@pytest.mark.parametrize("vin", [4.5, 5.0, 5.5])
def test_rail(supply, dmm, verify, vin):
    supply.set_voltage(vin)
    supply.enable_output()
    time.sleep(0.5)  # until the rail has settled
    verify("rail_3v3", dmm.measure_dc_voltage(), limit=V_RAIL)
```

`"rail_3v3"` is the name of the measurement. The limit passes from `low` to `high`, both ends included. `I_IN` has no low end, so any lower current passes.

## Saved reading

Run `pytest -v`. The four tests pass as before. Then list the runs and show the newest one, at the top of the list:

```bash
testerkit runs
testerkit show <run id>
```

```text
Measurements:
  i_in: 0.05 A [passed]  limit <= 0.1
  rail_3v3: 3.31 V [passed]  limit 3.2 to 3.4  at vin=4.5
  rail_3v3: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  rail_3v3: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
```

A [measurement](../../tests/measurements.md) has its value, unit, limit and outcome. TesterKit also saved the input voltage, because `vin` is an argument of the test.

## Failure

Make the board look bad. In `tests/conftest.py`, change the reading of `dmm`:

```python
# tests/conftest.py (excerpt)
@pytest.fixture
def dmm():
    """The multimeter, simulated."""
    simulated = MagicMock()
    simulated.measure_dc_voltage.return_value = 3.12
    return simulated
```

`pytest -v` now shows three failed tests, each with its reason:

```text
E       testerkit.execution.verify.LimitFailure: rail_3v3 = 3.12 V fails limit 3.2 ≤ rail_3v3 ≤ 3.4 V
```

The readings are saved, although the tests failed:

```text
Measurements:
  i_in: 0.05 A [passed]  limit <= 0.1
  rail_3v3: 3.12 V [failed]  limit 3.2 to 3.4  at vin=4.5
  rail_3v3: 3.12 V [failed]  limit 3.2 to 3.4  at vin=5
  rail_3v3: 3.12 V [failed]  limit 3.2 to 3.4  at vin=5.5
```

`verify` saves the reading first, then stops the test at that line. `supply` still switches the output off.

## Error

A meter that doesn't answer says nothing about the board. Replace the same line to make the mock act like one:

```python
# tests/conftest.py (excerpt)
@pytest.fixture
def dmm():
    """The multimeter, simulated."""
    simulated = MagicMock()
    simulated.measure_dc_voltage.side_effect = TimeoutError("no reply from the multimeter")
    return simulated
```

pytest prints `FAILED` for this too. TesterKit keeps the two apart, and `testerkit show` says **errored**:

```text
Step Results:
   0. test_input_current: passed (1 measurements)
   1. test_rail: errored
      TimeoutError: no reply from the multimeter

Measurements:
  i_in: 0.05 A [passed]  limit <= 0.1
```

**Failed** means a reading was outside its limit, an `assert` was false or the test called `pytest.fail()`. **Errored** means something else stopped the test, so the board wasn't judged. [Outcomes](../../runs/outcomes.md) lists the others.

Change the line back to `simulated.measure_dc_voltage.return_value = 3.31`.

## Missing piece

The limits are variables in the test file, and each `verify` has to be given the right one. The [next lesson](limits-and-sweeps.md) states them beside the test.

## Related pages

- [Record a value](../../tests/record-a-value.md): save a reading without judging it, or a text.
- [Retries](../../tests/retries.md): repeat a test after an instrument didn't answer.
- [`02-verify`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify): a similar project to download.
