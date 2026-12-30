# 3. Limits and sweeps on the test

You state the limit and the input voltages above the test, so that its code only measures. You need the project from [lesson 2](saved-measurements.md), with the mock meter back at 3.31 V.

## Starting point

Each `verify` call names its limit in Python code. To see what a test checks, you have to read its body.

## Limit marker

`testerkit_limits` is a marker from TesterKit. It gives a limit to each measurement, by name:

```python
# tests/test_board.py
import time

import pytest


@pytest.mark.testerkit_limits(i_in={"high": 0.1, "unit": "A"})
def test_input_current(supply, verify):
    supply.set_voltage(5.0)
    supply.enable_output()
    time.sleep(0.5)  # until the board has settled
    verify("i_in", supply.measure_current())


@pytest.mark.testerkit_limits(rail_3v3={"low": 3.2, "high": 3.4, "unit": "V"})
@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_rail(supply, dmm, verify, vin):
    supply.set_voltage(vin)
    supply.enable_output()
    time.sleep(0.5)  # until the rail has settled
    verify("rail_3v3", dmm.measure_dc_voltage())
```

`verify("rail_3v3", ...)` has no limit of its own now. It looks for one named `rail_3v3`, and finds it in the marker. Run `pytest -v`: the tests pass, and the saved readings have the same limits as before.

**The two names have to match.** With `v_rial` in the marker, the reading isn't judged. In development, the test passes, with a warning:

```text
ConfigWarning: verify('rail_3v3', ...) has no limit, so it was recorded without judging. Did you mean 'v_rial', which has a limit under limits:? ...
```

`testerkit show` then says `done` for the reading, which means saved and not judged. In other phases, a missing limit stops the test, unless you turn [that policy](../../profiles/policies.md) off.

## Sweep

A sweep runs a test under several conditions. `testerkit_sweeps` takes the place of pytest's `parametrize` from lesson 1. The results are the same here. The difference comes in the next lesson: a sequence uses the same form, `{vin: [4.5, 5.0, 5.5]}`.

For evenly spaced values, TesterKit has a function:

```python
# tests/test_board.py (excerpt)
from testerkit import linear


@pytest.mark.testerkit_limits(rail_3v3={"low": 3.2, "high": 3.4, "unit": "V"})
@pytest.mark.testerkit_sweeps([{"vin": linear(start=4.5, stop=5.5, count=3)}])
def test_rail(supply, dmm, verify, vin):
    supply.set_voltage(vin)
    supply.enable_output()
    time.sleep(0.5)  # until the rail has settled
    verify("rail_3v3", dmm.measure_dc_voltage())
```

## Vectors

Each set of conditions that a sweep produces is a **vector**. This sweep has three, and each one is a test of its own in the output:

```text
tests/test_board.py::test_input_current PASSED                           [ 25%]
tests/test_board.py::test_rail[4.5] PASSED                               [ 50%]
tests/test_board.py::test_rail[5.0] PASSED                               [ 75%]
tests/test_board.py::test_rail[5.5] PASSED                               [100%]
```

`supply` runs again for each vector, so the output is off between them. `testerkit show` prints the vector after each reading:

```text
Measurements:
  i_in: 0.05 A [passed]  limit <= 0.1
  rail_3v3: 3.31 V [passed]  limit 3.2 to 3.4  at vin=4.5
  rail_3v3: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  rail_3v3: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
```

A sweep can have more than one input, such as voltage and load. [Sweeps](../../tests/sweeps.md) shows how they combine.

## Missing piece

A new limit still means editing the test file, and a second product with other limits would need a copy of the tests. The [next lesson](sequence.md) moves both markers to a YAML file.

## Related pages

- [Limits](../../limits/limits.md): every way to write a limit.
- [Settings on a test](../../configuration/settings-on-a-test.md): the other markers.
- [`03-inline-limits`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/03-inline-limits): a similar project to download.
