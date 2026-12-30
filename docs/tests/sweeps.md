# Sweeps

A sweep runs a test under several conditions, such as input voltages and load currents. Each reading is saved with its conditions, so one measurement can be made under each. In a plain `for` loop, the second reading of the same name [stops the test](measurements.md#names). A single condition needs no sweep; [record it as an input](inputs-and-outputs.md).

This test checks a 3.3 V supply rail at three input voltages, each with two loads:

```python
# tests/test_load.py
import pytest

V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}, {"load": [0.1, 0.5]}])
def test_rail_under_load(verify, psu, eload, dmm, vin: float, load: float) -> None:
    """Check the rail at each input voltage and load current."""
    psu.set_voltage(vin)
    psu.enable_output()
    eload.set_current(load)
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

[pytest](https://docs.pytest.org/en/stable/), a testing library, runs the test. `testerkit_sweeps` is a [marker](https://docs.pytest.org/en/stable/how-to/mark.html), a label above a test that pytest reads. It gives the arguments `vin`, in volts, and `load`, in amperes, their values.

The other arguments are [fixtures](tests.md#arguments), functions that prepare something for a test. `verify`, from TesterKit, saves a reading and judges it against `V_RAIL`. `psu` and `dmm` are the [mock](../stations/mocks.md) power supply and multimeter of the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), defined in `conftest.py`, pytest's file for shared definitions. `eload`, an electronic load that draws a set current from the rail, is added there, as a stand-in class:

```python
# conftest.py (addition)
class SimulatedLoad:
    """Stands in for an electronic load."""

    def set_current(self, amps: float) -> None:
        """Accept a current and do nothing."""


@pytest.fixture
def eload() -> SimulatedLoad:
    return SimulatedLoad()
```

The tests here leave the supply on; [Write a test](write-a-test.md) shows how a test switches it off.

## Vector

A vector is one set of conditions that a sweep produces, such as 4.5 V with 0.1 A. The sweep above produces six. TesterKit's `show` command prints the reading of each, always 3.31 V from the mock multimeter, and its conditions in alphabetical order:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at load=0.1, vin=4.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at load=0.5, vin=4.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at load=0.1, vin=5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at load=0.5, vin=5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at load=0.1, vin=5.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at load=0.5, vin=5.5
```

## Pairing and nesting

Each entry of the list, in curly brackets, is a layer. **Layers are nested, so they multiply:** the second runs for each value of the first, which changes least often. Put a condition that is [slow to change](context.md#change-detection), such as temperature, in the first layer.

**Names in one layer are paired,** for conditions that belong together, such as an input voltage and its load. This sweep produces three vectors:

```python
# tests/test_load.py (the list in the marker)
[{"vin": [4.5, 5.0, 5.5], "load": [0.1, 0.5, 0.5]}]
```

The lists must have the same length.

## Generators

A generator is a function that returns a list. Here `linear` gives 4.5, 4.75, 5.0, 5.25 and 5.5:

```python
# tests/test_load.py (the changed lines)
from testerkit import linear


@pytest.mark.testerkit_sweeps(
    [{"vin": linear(start=4.5, stop=5.5, step=0.25)}, {"load": [0.1, 0.5]}]
)
def test_rail_under_load(verify, psu, eload, dmm, vin: float, load: float) -> None:
    ...
```

- **`linear`** takes `step` or `count`.
- **`logarithmic(start=10, stop=1000, count=3)`** gives 10, 100 and 1000.
- **`repeat(value=5.0, count=3)`** gives 5.0 three times.

## Loop owner

The test's arguments decide who loops. Above, pytest runs the test once for each vector. A test that takes `vectors`, a fixture from TesterKit, runs once and loops itself. Each reading is saved under its vector:

```python
# tests/test_loop.py
import pytest

V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_rail_in_loop(vectors, verify, psu, dmm) -> None:
    """Check the rail at each input voltage, in one test."""
    for vector in vectors:
        psu.set_voltage(vector["vin"])
        psu.enable_output()
        verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

Use `vectors` when the setup is too slow to repeat: code before the loop, and fixtures that pytest prepares for each test, run once. When something goes wrong:

- **An error, a false `assert` or `pytest.fail()`** ends the loop. When pytest loops, the other vectors still run. But in a [sequence](../sequences/sequences.md), the YAML file that lists what to run, an error, unlike a false `assert`, [stops the run](../sequences/failures-and-errors.md) by default.
- **A [retry](retries.md),** running a test again after a failure or an error, repeats the whole loop instead of one vector.

After a missed limit, the remaining vectors run by default in both cases.

## Sweep levels

A sweep can also be set on these, among others:

- **A test class,** a group of tests in Python. Without a sequence, all its tests run for one vector, then for the next. In a sequence, each step runs all vectors first.
- **A step,** an entry in a sequence or [profile](../profiles/profiles.md), a file of run settings.
- **A whole sequence,** or a [called sequence](../sequences/called-sequences.md), one that a step runs. Its steps run for one vector, then for the next, and get the values through [parameters](../sequences/parameters.md).

A class and its tests multiply, as do a sequence and its steps. A step's sweep replaces the one in the code, on the test and its class. A test that takes `vectors` runs once per vector of its sequence or, without a sequence, of its class. `vectors` holds the test's own sweep and, in a sequence, also that of its class. This step gives the first test ten vectors:

```yaml
# sequences/rail.yaml
steps:
  - name: rail_under_load
    test: tests/test_load.py::test_rail_under_load
    sweeps:
      - {vin: {linear: {start: 4.5, stop: 5.5, step: 0.25}}}
      - {load: [0.1, 0.5]}
```

## parametrize

pytest's own marker [`parametrize`](https://docs.pytest.org/en/stable/how-to/parametrize.html#pytest-mark-parametrize-parametrizing-test-functions) produces vectors too. When two are stacked above a test, the lower one is the outer loop. A step's sweep replaces only the names it repeats from `parametrize`, but all of `testerkit_sweeps`.

## Skipped values

A value that must not be set, on this board or this bench, can be marked with pytest's `skip`, or with `skipif` and its condition. A test that takes `vectors` leaves it out of its loop, as pytest leaves it out when pytest loops:

```python
# tests/test_limits.py
import pytest

too_high = pytest.mark.skip(reason="this board takes 6 V at most")


@pytest.mark.parametrize("vin", [3.3, 5.0, pytest.param(12.0, marks=too_high)])
def test_rail_up_to_6v(vectors, measure, psu, dmm) -> None:
    for vector in vectors:
        psu.set_voltage(vector["vin"])
        psu.enable_output()
        measure("v_rail", dmm.measure_dc_voltage(), unit="V")
```

The loop runs for 3.3 V and 5 V, and `show` lists the third vector with the reason:

```text
      skipped at vin=12: this board takes 6 V at most
```

With several sweeps, every combination with the skipped value is left out. If all values are left out, the test is skipped. In a sweep of `testerkit_sweeps`, of a profile or of a sequence, write the mark as `{value: 12.0, marks: [skip]}`. A sequence takes `{value: 12.0, id: high}` in a step's `sweeps` and in its own, as a profile does: the test gets the value, and the step is named with the id. A test that takes `vectors` takes no other mark on a value, such as `xfail` or one of your own: the test ends with an error before it starts.

## Recorded vectors

A vector is saved with its measurements, its conditions as [inputs](inputs-and-outputs.md#automatic-inputs), and its [outputs](inputs-and-outputs.md#outputs), other values the test records.

Vectors left over by an early stop are in the results as not started. `show`, the [run's page](../operator-ui/run-page.md), a browser screen, and the HTML and PDF [reports](../analysis/reports.md) list them with their values and the reason, and so does a [query from Python](../analysis/query-from-python.md).

## Related pages

- [Sweep a condition](sweep-a-condition.md): write a sweep in code or in a sequence.
- [Data model](../data/data-model.md): how vectors are saved.
- [pytest markers](../reference/pytest-markers.md): every form of `testerkit_sweeps`.
