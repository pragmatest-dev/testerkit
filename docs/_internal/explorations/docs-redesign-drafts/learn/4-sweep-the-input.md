# 4. Sweep the input voltage

A board that works at exactly 5.0 V may not work at the edges of its input range. In this step we run the same check at several input voltages without copying the test.

## Add the sweep

List the values, and take `vin` as an argument:

```python
# tests/test_power_board.py
import pytest


@pytest.mark.testerkit_sweeps([{"vin": [4.0, 4.5, 5.0, 5.5]}])
def test_output_voltage(vin, psu, dmm, verify):
    psu.set_voltage(vin)
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage(), limit={"low": 3.135, "high": 3.465, "unit": "V"})


def test_input_current(psu, measure):
    psu.set_voltage(5.0)
    psu.enable_output()
    measure("input_current", psu.measure_current(), unit="A")
```

```bash
pytest -v --uut-serial PB-0001
```

```text
tests/test_power_board.py::test_output_voltage[4.0] FAILED               [ 20%]
tests/test_power_board.py::test_output_voltage[4.5] PASSED               [ 40%]
tests/test_power_board.py::test_output_voltage[5.0] PASSED               [ 60%]
tests/test_power_board.py::test_output_voltage[5.5] PASSED               [ 80%]
tests/test_power_board.py::test_input_current PASSED                     [100%]
E   testerkit.execution.verify.LimitFailure: output_voltage = 2.9 V fails limit 3.135 ≤ output_voltage ≤ 3.465 V
1 failed, 4 passed in 0.07s
```

The line that starts with `@` is a **marker**. It gives pytest settings for the test below it.

Each value is its own **vector**: one set of conditions, with its own result. The board is fine from 4.5 V up. At 4.0 V the regulator runs out of headroom and the output drops to 2.9 V.

One bad vector doesn't hide the others, and `vin` is saved with every reading. Later you can plot the output against the input without adding anything to the test.

## Decide what it means

The sweep found a real limit of the design. Whether that's a fault depends on what the board promises. Ours is specified for 4.5 V to 5.5 V, so 4.0 V isn't a fair test. We'll take it out in the next step.

To sweep two things at once, such as input voltage and load, see [Sweeps](../build-tests/sweeps.md).

## Next

Changing the range means editing Python. Next we'll [move the settings into a sequence](5-move-settings-into-a-sequence.md), where anyone on the team can change them.
