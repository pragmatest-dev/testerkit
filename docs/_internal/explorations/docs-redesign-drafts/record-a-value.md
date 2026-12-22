# Record a value

A test produces more than a pass or fail. There's the reading you judge, the reading you only want on file, the room temperature, and the voltage you set. TesterKit has one call for each, so that a year from now you can tell a promise from a note.

## Pick the right one

| You want to | Use | Can fail the unit |
|---|---|---|
| Judge a reading against a limit | `verify` | Yes |
| Keep a reading without judging it | `measure` | No |
| Note something about the surroundings, or keep a waveform or image | `observe` | No |
| Record a signal the whole time, such as temperature during a soak | `stream` | No |
| Save a setting you applied | `context.configure` | No |

If you're unsure between `verify` and `measure`, ask whether a bad value should stop the unit from shipping. If it should, use `verify`.

## Use them in a test

Ask for each one by name, the way you ask for an instrument:

```python
# tests/test_rail.py
def test_rail(psu, dmm, room, context, verify, measure, observe):
    psu.set_voltage(5.0)
    context.configure("vin", 5.0, unit="V")
    observe("room_temp", room.read(), unit="°C")

    measure("input_current", psu.measure_current(), unit="A")
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

`testerkit show` lists the readings and how each was judged:

```text
Measurements:
  input_current: 0.42 A [done]
  v_rail: 3.31 V [passed]
```

`input_current` is **done**: it's on file and nobody judged it. The room temperature and `vin` are saved with the **step**, which is what the results call one test. You'll see them under **Outputs** and **Inputs** on the results page.

In a [sweep](sweeps.md), the swept values are saved for you. You only need `context.configure` for a setting you apply yourself.

## Name it for the person reading the results

Limits, charts and comparisons all find a reading by its name. Rename `v_rail` to `vrail` and its history starts again from zero.

- **Say what it is, not how you measured it:** `v_rail`, not `dmm_reading_2`.
- **Keep the name the same** in every test and on every bench.
- **Always give a unit.** `3.31` alone could be volts or amps.

## Good to know

- **`verify` and `measure` take one number.** For a waveform, save it with `observe`, then `verify` a number you worked out from it, such as its overshoot. See [Waveforms](waveforms.md).
- **For text, use `assert`.** To check a firmware version, save it with `observe` and compare it with `assert`.
- **`verify` needs a limit from somewhere:** the call, the [sequence](sequences.md), a [profile](profiles.md) or the [part](limits-from-a-part-spec.md). Without one, the step is [errored](outcomes.md).
- **An empty reading is errored, not passed.** If the meter returns nothing, `verify` saves the step as [errored](outcomes.md), though pytest prints `PASSED`.
- **Use a new name for each reading in a test.** A second reading with the same name stops the test.
