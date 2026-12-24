# Sweeps

A sweep runs the same test at several conditions, such as input voltage, load or temperature.

A rail that's fine at 5 V and no load can still drop out at 4.5 V and full load. Testing one condition misses that. Copying the test for each condition works until the third copy. With a sweep you list the values once, and every combination gets its own result.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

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

Each entry in the list is a loop, and the next entry is a loop inside it. It's what you'd write by hand as:

```python
for vin in [4.5, 5.0, 5.5]:
    for load in [0.0, 0.5, 1.0]:
        ...  # the test
```

**Entries nest; names inside one entry move together.** That rule tells you how often any sweep runs. This one runs 3 × 3 = 9 times, and finds the corner where the board fails:

| | 0.0 A | 0.5 A | 1.0 A |
|---|---|---|---|
| **4.5 V** | passed | passed | **failed** |
| **5.0 V** | passed | passed | passed |
| **5.5 V** | passed | passed | passed |

pytest prints a line for each, with the values in square brackets:

```text
tests/test_rail.py::test_rail[4.5-0.0] PASSED
tests/test_rail.py::test_rail[4.5-0.5] PASSED
tests/test_rail.py::test_rail[4.5-1.0] FAILED
tests/test_rail.py::test_rail[5.0-0.0] PASSED
…
E   testerkit.execution.verify.LimitFailure: v_rail = 3.12 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
1 failed, 8 passed
```

Each combination is a [**vector**](../fundamentals/runs-steps-vectors-measurements.md). A failed vector doesn't stop the others (in a [sequence](sequences.md), one that [errors](order-dependencies-and-stopping.md) does), and `vin` and `load` are saved with every reading, so [like is compared with like](../fundamentals/what-makes-results-comparable.md#the-same-conditions). To run only the failed one again, [give pytest its name](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run):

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

This is one loop, so it runs three times, not nine: 4.5 V with 0.5 A, 5.0 V with 1.0 A and 5.5 V with 0.8 A. The lists must be the same length, or one of them would run out of partners.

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
- **A chamber that's off isn't the unit's fault.** So the test raises an error and doesn't use `verify`. The vector is saved as [errored](../fundamentals/outcomes.md).

### When you can't ask

Some settings can't be read back. For those, `context.changed` tells you when a value in the list differs from the one in the vector before:

```python
    if context.changed("load"):
        relay_box.select(load)
```

On the first vector there's nothing before it, so everything counts as changed and the relay is always set once. For the sweep above:

| Vector | `temp` changed | `load` changed |
|---|---|---|
| 25 °C, 0.0 A | yes | yes |
| 25 °C, 1.0 A | no | yes |
| 85 °C, 0.0 A | yes | yes |
| 85 °C, 1.0 A | no | yes |

It compares the values in the list and knows nothing about the hardware. It remembers a value only if the test asked about it. If the vector breaks right after the change, the next vector or a [retry](retries.md) sees "changed" again, so the setting is made once more. When the instrument can answer, ask the instrument.

## Generate the values

Typing twenty voltages invites a typo. Give a start, a stop and a step:

```python
from testerkit import linear

@pytest.mark.testerkit_sweeps([{"vin": linear(start=4.5, stop=5.5, step=0.25)}])
```

Both ends are included, so the steps must land exactly on the last value. From 0 to 1 in steps of 0.3 ends at 0.9, and TesterKit refuses it. It doesn't guess whether you wanted 0.9 or 1:

```text
linear step 0.3 does not land on stop 1 (last value 0.9)
  Fix: use step 0.25, or count, or stop 0.9
```

When the number of values matters more than the spacing, use `count` in place of `step`. For frequencies, `logarithmic(start=10, stop=1000, count=3)` gives 10, 100 and 1000.

## Set it outside the test

You may want three voltages on the line and twenty in the lab. Put the sweep in a [sequence](sequences.md), and the test stays the same. That's the reason to use `testerkit_sweeps` and not pytest's own [`parametrize`](https://docs.pytest.org/en/stable/how-to/parametrize.html#pytest-mark-parametrize-parametrizing-test-functions), which a sequence [can't replace as a whole](../fundamentals/where-a-setting-comes-from.md#good-to-know):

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

**A step's `sweeps` replaces the whole sweep in the test.** Nothing of the old one is left, so the file always shows the full set of conditions. Leave `load` out here and it has no values at all. The run then stops before the first step, unless `params` or a default in the test gives it one:

```text
step 'rail': argument `load` of `tests/test_rail.py::test_rail` is not a fixture and gets no value
```

`testerkit validate` doesn't catch this.

### Hold one value still

To test only at full load, give that value in `params`. It takes the place of that one name, and the rest of the test's sweep still runs:

```yaml
  - name: rail_full_load
    test: tests/test_rail.py::test_rail
    params: {load: 1.0}
```

This runs three vectors, one for each `vin`.

## Loop inside the test

Normally TesterKit does the looping: it runs the test once for each vector, and sets everything up again each time. If the setup is slow, such as a ten-minute warm-up, take `vectors` as an argument. The test then runs once and loops itself:

```python
# tests/test_rail_warm.py
import pytest


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_rail_warm(vectors, warm_board, dmm, verify):
    for vector in vectors:
        warm_board.set_voltage(vector["vin"])
        verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

`warm_board` is a [pytest fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#requesting-fixtures) of your own that warms the board up and gives you the supply. Here it runs once, not three times. pytest prints one line, and every vector is still saved:

```text
tests/test_rail_warm.py::test_rail_warm FAILED

Measurements:
  v_rail: 3.12 V [failed]  limit 3.2 to 3.4  at vin=4.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
```

| | TesterKit loops | The test loops |
|---|---|---|
| Setup made for the test | Runs again for each vector | Runs once |
| Run one vector alone | `pytest "tests/test_rail.py::test_rail[4.5-1.0]"` | Not possible |
| A [retry](retries.md) repeats | The vector that went wrong | The whole loop, from the first vector |
| A reading misses its limit | The other vectors still run | The same |
| Something breaks, such as a meter that doesn't reply | The other vectors still run. In a [sequence](sequences.md) the run stops, unless the step says `on_error: continue` | The loop ends, and the other vectors don't run |

With `on_fail: stop`, both end at the first vector that misses its limit.

**Let TesterKit loop unless the setup is too slow to repeat.** One missed reply then costs you one vector, not all that come after it.

## Good to know

- **Use one `testerkit_sweeps` per test.** Two of them stop the run with an error, because nothing would say which is the outer loop. Put both entries in one list.
- **A sweep on a class repeats the whole class.** Every test runs at 25 °C, then every test runs at 85 °C, so the chamber moves once. Put only one entry on the class, and sweep the rest on the tests. With two entries on a class, the first one changes at every vector today, so the chamber would soak each time.
- **If several boards share a chamber, reserve it for the whole class.** Between two tests it's free, so another board can change the temperature, and nothing warns you. See [Two boards in one chamber](several-units.md#two-boards-in-one-chamber).
- **In a loop of your own, a false `assert` ends the loop,** as an error does. An empty reading doesn't: the loop finishes, then the step is errored.

OPEN: question 8 in docs-plan.md, whether to split this page. The part on slow changes and the chamber would be the second page.
