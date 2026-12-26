# Sweep a condition

At the end of this page, a test checks a 3.3 V rail over a range of input voltages, set in code or in a sequence. Read [Sweeps](sweeps.md) first; it explains vectors, layers and who loops.

Work in a copy of the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. Add the `powered_psu` fixture and `tests/test_output_voltage.py` from [Write a test](write-a-test.md#safe-exit). The fixture switches the supply off after each test.

## Marker

List the values in `testerkit_sweeps` above the test, and take the name as an argument:

```python
# tests/test_input_range.py
import time

import pytest

V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_input_range(powered_psu, dmm, verify, vin: float) -> None:
    """Check the rail at each input voltage."""
    powered_psu.set_voltage(vin)
    time.sleep(0.5)  # until your rail has settled
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

`pytest -v tests/test_input_range.py` shows each vector:

```text
tests/test_input_range.py::test_input_range[4.5] PASSED                  [ 33%]
tests/test_input_range.py::test_input_range[5.0] PASSED                  [ 66%]
tests/test_input_range.py::test_input_range[5.5] PASSED                  [100%]
```

Before you use real instruments, check that your board accepts every value of the sweep. The supply starts at 5 V for each vector, then goes to `vin`. If your board mustn't see 5 V, change the voltage in the fixture.

## Sequence step

In a [sequence](../sequences/sequences.md), a step's `sweeps` changes the values without editing the test. It replaces the marker's sweep:

```yaml
# sequences/rail_sweep.yaml
steps:
  - name: input_range
    test: tests/test_input_range.py::test_input_range
    sweeps:
      - {vin: {linear: {start: 4.5, stop: 5.5, step: 0.25}}}
  - name: output_voltage
    test: tests/test_output_voltage.py::test_output_voltage
```

`pytest -v --sequence rail_sweep` runs the first step at 4.5, 4.75, 5.0, 5.25 and 5.5 V.

A [profile](../profiles/profiles.md), a file of run settings, can replace the step's sweep in turn, with `sweeps` or with one fixed value:

```yaml
# profiles/nominal.yaml
description: Nominal input only
sequence: rail_sweep
steps:
  input_range:
    params: {vin: 5.0}
```

`pytest --test-profile nominal` then runs the step once, at 5.0 V. If one file gives a step both `params` and `sweeps` for the same name, the sweep applies.

`testerkit validate` prints the vectors of each sequence without running a test.

## Generators

A generator, such as `linear` above, writes the list for you:

| In a sequence or profile | In Python, from `testerkit` | Values |
|---|---|---|
| `{linear: {start: 4.5, stop: 5.5, step: 0.5}}` | `linear(start=4.5, stop=5.5, step=0.5)` | 4.5, 5.0, 5.5 |
| `{linear: {start: 4.5, stop: 5.5, count: 3}}` | `linear(start=4.5, stop=5.5, count=3)` | 4.5, 5.0, 5.5 |
| `{logarithmic: {start: 10, stop: 1000, count: 3}}` | `logarithmic(start=10, stop=1000, count=3)` | 10, 100, 1000 |
| `{repeat: {value: 5.0, count: 3}}` | `repeat(value=5.0, count=3)` | 5.0, 5.0, 5.0 |

`start` and `stop` are both included. A `step` that misses `stop` is refused before any test runs, here for 3.3 to 5.5 V in steps of 0.5 V:

```text
linear step 0.5 does not land on stop 5.5 (last value 5.3)
  Fix: use step 0.44, or count, or stop 5.3
```

## In-test loop

In the test above, `powered_psu` switches the supply off and on for each vector. To keep it on, take `vectors`, a TesterKit fixture, and loop in the test:

```python
# tests/test_input_loop.py
import time

import pytest

V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_input_loop(vectors, powered_psu, dmm, verify) -> None:
    """Check the rail at each input voltage, in one test."""
    for vector in vectors:
        powered_psu.set_voltage(vector["vin"])
        time.sleep(0.5)  # until your rail has settled
        verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

pytest shows one test, and each reading is saved with its `vin`. Unlike elsewhere, a failed `verify` in this loop doesn't stop the test: the rest of the loop body and the other vectors still run, then the test fails. A test that takes `vectors` and never loops over it is errored.

## Early stop

By default, a reading outside its limit doesn't end the sweep. To stop at the first one, set `on_fail: stop` on the step:

```yaml
# sequences/rail_sweep.yaml
steps:
  - name: input_range
    test: tests/test_input_range.py::test_input_range
    sweeps:
      - {vin: {linear: {start: 4.5, stop: 5.5, step: 0.25}}}
    on_fail: stop
  - name: output_voltage
    test: tests/test_output_voltage.py::test_output_voltage
```

With `measure_dc_voltage=3.12` for the mock multimeter in `conftest.py`, `testerkit show` with the run's ID prints, in part:

```text
Step Results:
   0. input_range: failed (1 measurements)
   1. output_voltage: never_ran
      not started: run stopped after `input_range` failed (on_fail: stop)

Measurements:
  v_rail: 3.12 V [failed]  limit 3.2 to 3.4  at vin=4.5
```

**The later steps don't run either.** To end only the sweep, put its step in a [called sequence](../sequences/called-sequences.md): the stop ends that one, and the caller goes on.

`on_fail: stop` also ends a loop over `vectors`. Without a sequence, `pytest -x` stops both forms at the first failure.

## Related pages

- [Failures and errors](../sequences/failures-and-errors.md): `on_fail` and `on_error`, and what each stops.
- [Setting precedence](../configuration/setting-precedence.md): which place wins.
- Examples: [`03-inline-limits`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/03-inline-limits) sweeps with markers, [`04-sequence`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence) in a sequence.
