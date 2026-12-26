# Reuse a sequence

At the end, two sequences call a third one with different values, and one of them repeats the call over a range of input voltages. You need a project with a [sequence](write-a-sequence.md) and the idea of a [called sequence](called-sequences.md).

The output here is from a stand-in for the supply, defined as the [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) `psu` in the project's `conftest.py`. **With the driver of a real supply there, these sequences power the board.** Set the voltages and current limits to what your board allows.

## Shared sequence

Put the shared steps in a file of their own. Declare what differs between the callers under `params`, with a default for each:

```yaml
# sequences/power_up.yaml
params:
  supply: 5.0        # V
  max_current: 0.2   # A

steps:
  - name: power_on
    action: tests/bench.py::power_on
    params:
      vin: {param: supply}
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {low: 0.0, high: {param: max_current}, unit: A}
```

`{param: supply}` takes the declared value. `power_on` receives it as its argument `vin`:

```python
# tests/bench.py (excerpt)
import time


def power_on(psu, vin):
    psu.set_voltage(vin)
    psu.set_current_limit(0.5)
    psu.enable_output()
    time.sleep(0.5)  # wait until the rail has settled


def power_off(psu):
    psu.disable_output()
```

`test_input_current` compares the supply's current reading with the limit `i_in`:

```python
# tests/test_power_board.py (excerpt)
def test_input_current(psu, verify):
    verify("i_in", psu.measure_current())
```

**Don't run `power_up` by itself on a real bench.** It has no cleanup, so the supply stays on.

## Call step

In the calling sequence, add a step with `sequence` and the file's name without `.yaml`. This one passes nothing, so the board gets the defaults, 5 V and at most 0.2 A:

```yaml
# sequences/usb_board.yaml
setup:
  - name: power_up
    sequence: power_up

steps:
  - name: rail_3v3
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

`test_rail` is a test that measures one channel of a multimeter. `power_off` is in the caller, because the board has to stay on after the call.

## Call values

For another board, copy `usb_board.yaml` to `motor_board.yaml`, its `cleanup` included. Pass other values under the call's `params`:

```yaml
# sequences/motor_board.yaml (under setup:)
  - name: power_up
    sequence: power_up
    params:
      supply: 12.0
      max_current: 0.1
```

Check the files with `testerkit validate`, then run one with `pytest --sequence motor_board`. `testerkit show` with the run's ID shows the limit of the 12 V board. A passed value is saved with the call, not with the readings inside it:

```text
Measurements:
  i_in: 0.05 A [passed]  limit 0 to 0.1
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at channel=1
```

A value has to be of the same kind as the default. With `supply: high`, the run doesn't start (the path is shortened, and `steps.power_up` can be a step of any list):

```text
sequences/motor_board.yaml: steps.power_up.params.supply: step 'power_up': `supply` is 'high' (text), but the interface default 5.0 makes it a number
  Fix: pass `supply` a number, or change `supply`'s default in `power_up`
```

To pass on a parameter of the calling sequence, write `supply: {param: <name>}`.

## Swept call

`sweeps` on the call repeats the whole called sequence, once for each value:

```yaml
# sequences/input_range.yaml
steps:
  - name: power_up
    sequence: power_up
    on_fail: stop
    params:
      max_current: 0.1
    sweeps:
      - {supply: [10.8, 12.0, 13.2]}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

```text
Step Results:
   0. power_up [steps]: passed
   1. power_on [steps]: done
   1. power_on [steps]: done
   1. power_on [steps]: done
   2. input_current [steps]: passed (1 measurements)
   2. input_current [steps]: passed (1 measurements)
   2. input_current [steps]: passed (1 measurements)
   3. power_off [cleanup]: done

Measurements:
  i_in: 0.056 A [passed]  limit 0 to 0.1  at supply=10.8
  i_in: 0.05 A [passed]  limit 0 to 0.1  at supply=12
  i_in: 0.045 A [passed]  limit 0 to 0.1  at supply=13.2
```

`show` groups the results by step. The steps ran as `power_on`, `input_current`, then again with the next voltage.

**`on_fail: stop` ends the sweep at the first failed voltage.** Without it, a board that takes too much current at 10.8 V still gets 12 V and 13.2 V.

The supply stays on between the voltages, because only the caller switches it off. If the called sequence has a `cleanup` of its own, it runs after each value.

- **The names under `sweeps` are parameters of the called sequence,** as under `params`. If a name is in both, the sweep applies.
- **Swept values are not compared with the default.** `supply: [low]` passes `testerkit validate`, and the text reaches `power_on`. Read the values before you run.

[Sweeps](../tests/sweeps.md) shows how to vary two parameters together.

## Related pages

- [Called sequences](called-sequences.md): what a call can set, and its result.
- [Sweeps](../tests/sweeps.md): pairs, combinations and generated values.
- [Write a profile](../profiles/write-a-profile.md): other values for a station or a phase, without another sequence.
