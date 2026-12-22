# Sweeps

A sweep runs the same test at several conditions, such as input voltage, load or temperature.

A rail that's fine at 5 V and no load can still drop out at 4.5 V and full load. Testing one condition misses that. Copying the test for each condition works until the third copy. With a sweep you list the values once, and every combination gets its own result.

## Sweep a value

List the values, and take the name as an argument of the test:

```python
# tests/test_rail.py
import pytest


@pytest.mark.testerkit_sweeps([
    {"vin": [4.5, 5.0, 5.5]},
    {"load": [0.0, 0.5, 1.0]},
])
def test_rail(vin, load, psu, eload, dmm, verify):
    psu.set_voltage(vin)
    eload.set_current(load)
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

Two entries make two loops, one inside the other. This one runs 3 × 3 = 9 times, and finds the corner where the board fails:

```text
tests/test_rail.py::test_rail[4.5-0.0] PASSED
tests/test_rail.py::test_rail[4.5-0.5] PASSED
tests/test_rail.py::test_rail[4.5-1.0] FAILED
tests/test_rail.py::test_rail[5.0-0.0] PASSED
…
1 failed, 8 passed
```

Each combination is a **vector**. A failed vector doesn't stop the others (in a [sequence](sequences.md), one that [errors](order-dependencies-and-stopping.md) does), and `vin` and `load` are saved with every reading. To run only the failed one again, name it:

```bash
pytest "tests/test_rail.py::test_rail[4.5-1.0]"
```

### Step two values together

Sometimes values belong in pairs, such as a different load at each input. Put both in one entry:

```python
@pytest.mark.testerkit_sweeps([
    {"vin": [4.5, 5.0, 5.5], "load": [0.5, 1.0, 0.8]},
])
```

This runs three times, not nine. The lists must be the same length.

## Put slow changes first

A supply settles in milliseconds. A chamber takes twenty minutes. The first entry is the outer loop and changes least often, so list the slowest one first.

### Try it: what does the order cost?

Three temperatures, three input voltages and five loads make 45 vectors in any order. Move `temp` down and watch the time spent waiting for the chamber.

<!-- widget: sweep -->

| Position of `temp` | Chamber changes | At 20 minutes each |
|---|---|---|
| First | 3 | 1 hour |
| Last | 45 | 15 hours |

### Skip the wait when it's already there

The right order only saves time if the test doesn't set the chamber again for every load. Ask the chamber first:

```python
# tests/test_rail_temp.py
import pytest


@pytest.mark.testerkit_sweeps([
    {"temp": [25, 85]},
    {"load": [0.0, 1.0]},
])
def test_rail(temp, load, chamber, eload, dmm, observe, verify):
    if abs(chamber.read_temperature() - temp) > 2:
        chamber.set_temperature(temp)

    actual = chamber.read_temperature()
    observe("chamber_temp", actual, unit="°C")
    if abs(actual - temp) > 2:
        raise RuntimeError(f"chamber is at {actual} °C, not {temp} °C")

    eload.set_current(load)
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

- **`temp` is what you asked for, not what you got.** TesterKit saves the value from the list. The `observe` line saves the real one beside it.
- **A chamber that's off isn't the unit's fault.** So the test raises an error and doesn't use `verify`. The vector is saved as [errored](outcomes.md).

### When you can't ask

Some settings can't be read back. For those, `context.changed` tells you when a value differs from the vector before:

```python
    if context.changed("load"):
        relay_box.select(load)
```

It compares the values in the list and knows nothing about the hardware. If the change itself fails, a [retry](retries.md) or the next vector sees "no change" and skips it. When the instrument can answer, ask the instrument.

## Generate the values

Typing twenty voltages invites a typo. Give a start, a stop and a step:

```python
from testerkit import linear

@pytest.mark.testerkit_sweeps([{"vin": linear(start=4.5, stop=5.5, step=0.25)}])
```

Both ends are included. Use `count` in place of `step` for a number of values, or `logarithmic(start=10, stop=1000, count=3)` for frequencies.

## Set it outside the test

You may want three voltages on the line and twenty in the lab. Put the sweep in a [sequence](sequences.md), and the test stays the same:

```yaml
# sequences/rail_lab.yaml
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: {linear: {start: 4.5, stop: 5.5, step: 0.25}}
      - load: [0.0, 0.5, 1.0]
```

`testerkit validate` lists the values and counts the vectors before you run anything:

```text
sequences/rail_lab.yaml OK
  rail: vin(5) = {linear: {start: 4.5, stop: 5.5, step: 0.25}} = [4.5, 4.75, 5.0, 5.25, 5.5]
  rail: load(3) = [0.0, 0.5, 1.0]
  rail: 15 vectors = vin(5) × load(3)
```

A step's `sweeps` replaces the whole sweep in the test, not one value of it. If you leave `load` out here, the run stops and says so, unless `params` or the test gives it a value. `testerkit validate` doesn't catch this.

### Hold one value still

To test only at full load, give that value in `params`. The other sweeps in the test still run:

```yaml
  - name: rail_full_load
    test: tests/test_rail.py::test_rail
    params: {load: 1.0}
```

This runs three vectors, one for each `vin`.

## Good to know

- **Use one `testerkit_sweeps` per test.** Two of them stop the run with an error. Put both entries in one list.
- **A sweep on a class repeats the whole class.** Every test runs at 25 °C, then every test runs at 85 °C. Put only one entry on the class, and sweep the rest on the tests.
- **If several boards share a chamber, keep it.** Otherwise one board can change the temperature between another board's tests. Add `@pytest.mark.usefixtures("chamber")` to the class, or `reserve: [chamber]` to the sequence. A single test keeps it for its whole sweep.
- **A [retry](retries.md) repeats one vector,** not the sweep.
- **You can write the loop yourself.** Take `vectors` as an argument and loop over it. A failed `verify` lets the loop go on unless the step says `on_fail: stop`. Any other error ends it, and the remaining vectors don't run. An empty reading is the exception: the loop finishes, then the step is errored. A retry starts the loop again from the beginning.
