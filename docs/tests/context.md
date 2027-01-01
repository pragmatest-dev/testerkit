# Context

`context` gives a test what is active right now: the unit under test (UUT), the station it is on, the conditions of this reading and the limits that apply. This test prints some of it:

```python
# tests/test_context.py
def test_print_context(context) -> None:
    """Print which unit is being tested, and where."""
    print("Unit:", context.run.uut.uut_serial_number)
    print("Phase:", context.run.test_phase)
    print("Station:", context.station.name)
    print("Part:", context.part.part_number)
```

[pytest](https://docs.pytest.org/en/stable/), a testing library, runs the test and passes in `context`, an [argument](tests.md#arguments) from TesterKit. The test runs in the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments). The tests here are started with `-s`, which shows what a passing test prints, and with `--no-sequence`, because the example otherwise runs only the tests of its [sequence](../sequences/sequences.md), a YAML file that lists what to run. Among pytest's own lines, this appears:

```text
Unit: SN001
Phase: development
Station: Bench 01
Part: DEMO-BUCK-3V3
```

SN001 was given when the tests were started; `development` is the default phase. The serial number is known only then, and the same test can run on several benches. A test that needs such a fact, for example to write the serial number to the board, reads it from `context`. Other tests leave it out.

`context.configure` saves an input, a condition you set, and `context.observe` an output, another value without a limit. `context.inputs` and `context.outputs` read them. [Inputs and outputs](inputs-and-outputs.md) covers both.

## Active run

`context.run` is the current [run](../runs/runs.md). A run is one unit tested once, with its results. It has:

- **`context.run.uut`** is the UUT, with its `uut_serial_number`, `uut_part_number`, `uut_revision` and `uut_lot_number`. The serial number is an empty string when none was given.
- **`context.run.test_phase`** is the [phase](../profiles/phases.md), the stage of testing the product is in, such as `development` or validation.

## Station and part

- **`context.station`** is the [station](../stations/stations.md), the test bench as described in YAML.
- **`context.part`** is the [part](../parts/parts.md), the specification of the product, also in YAML.

Each is `None` when there is none. Without a station, the first example stops with an error at `context.station.name`.

## Parameters

A [fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are), a function that prepares something for a test, may need the test's condition before the test starts. It gets `context` as an argument, like a test. This one switches the supply on:

```python
# conftest.py
import pytest


@pytest.fixture
def supply(context, psu):
    """Apply the input voltage of the test, or 5 V."""
    psu.set_voltage(context.inputs.get("vin", 5.0))
    psu.enable_output()
    return psu
```

`psu` is the example's power supply. It is a [mock](../stations/mocks.md), an object that takes the place of a driver and returns preset values. `vin`, the input voltage, comes from a [sweep](sweeps.md), which runs a test under several conditions, or from a [parameter](../sequences/parameters.md) in a sequence. `context.inputs` holds the values that are set, by name. When neither sets `vin`, `context.inputs.get` gives 5.0, and `None` without the second value. `context.inputs["vin"]` is then an error that names it. In a test that loops over the sweep itself with `vectors`, the fixture runs before the loop and gets 5.0.

## Limits

`context.limits` gives, by name, the [limit](../limits/limits.md) that `verify`, TesterKit's function for judging a reading, would use right now. It can help choose the multimeter's range. Here `testerkit_limits`, a [marker](https://docs.pytest.org/en/stable/how-to/mark.html) or label above the test, sets the limit:

```python
# tests/test_context.py (addition)
import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_print_limit(context) -> None:
    """Print the limit that verify would use for v_rail."""
    limit = context.limits["v_rail"]
    print("Limit:", limit.low, "to", limit.high, limit.unit)
```

```text
Limit: 3.2 to 3.4 V
```

When the limit has [bands](../limits/bands.md), limits that differ by condition, `context.limits` gives the one for the current condition. If no band fits and the limit has no values outside its bands, the test stops with an error.

**`context.limits` doesn't know what a `verify` call says.** A limit written in the call is not found. With `verify("v_rail", 3310.0, unit="mV")`, the limit above is judged in millivolts, and `context.limits["v_rail"]` still gives 3.2 to 3.4 V. The same goes for `characteristic=`. If there is no other limit, `context.limits["v_rail"]` raises `KeyError` and `context.limits.get("v_rail")` gives `None`. The [`limits` fixture](../reference/pytest-fixtures.md#limits) is the same mapping.

## Change detection

A setting can need time to settle. In a sweep, `context.changed` tells whether a value is new, so the test waits only then. This test takes two readings at each input voltage:

```python
# tests/test_settling.py
import time

import pytest


@pytest.mark.testerkit_sweeps([{"vin": [5.0, 5.5]}, {"reading": [1, 2]}])
def test_rail_repeated(context, measure, psu, dmm, vin: float, reading: int) -> None:
    """Take two readings at each input voltage, and let the board settle once."""
    if context.changed("vin"):
        print("Setting", vin, "V")
        psu.set_voltage(vin)
        psu.enable_output()
        time.sleep(0.5)
    print("Reading", reading, "at", vin, "V")
    measure("v_rail", dmm.measure_dc_voltage(), unit="V")
```

`dmm` is the mock multimeter, and `measure` saves a number without judging it. The marker `testerkit_sweeps` runs the test for each `vin`, and within it for each `reading`, a counter. The examples here leave the supply on; [Write a test](write-a-test.md) shows a safe end.

```text
Setting 5.0 V
Reading 1 at 5.0 V
Reading 2 at 5.0 V
Setting 5.5 V
Reading 1 at 5.5 V
Reading 2 at 5.5 V
```

`changed` is true the first time, and when the value differs from the last one the test asked about. If it was true and the test then stops with an error, a skip or a failed `assert`, Python's own check, it is true again in the next execution, a [retry](retries.md) included, so the setup is repeated. The skip may come before the setting was made. A reading outside its limit doesn't cause that.

`context.last("vin")` gives the value of `vin` in the execution before, so 5.0 at the first reading at 5.5 V, and `None` at the start.

**`changed` doesn't read the instrument.** If the instrument can report the setting, compare that.

**A name that was never set has not changed.** `context.changed("vim")` is false, and a warning names the line:

```text
"vim" is not an input of this test, so changed("vim") can't notice a change.
For a helper that runs in several tests: if "vim" in context.inputs:
```

`list(context.inputs)` lists the inputs there are. The run goes on, and the warning is saved with it. It appears once for a name and line in a test, not once for each vector. `context.last` warns the same way when it gets no second value and the name is neither an input nor an [output](inputs-and-outputs.md), but not before one execution has run to its end.

## Fixtures

Each part of `context` that a test reads or calls is also a [fixture](../reference/pytest-fixtures.md) of the same name, and gives the same thing. A test that needs only the inputs can name them:

```python
def test_rail_setting(inputs, psu):
    psu.set_voltage(inputs.get("vin", 5.0))
```

`changed` and `last` are on `context` only.

## Related pages

- [Context reference](../reference/python-context.md): everything on `context`.
