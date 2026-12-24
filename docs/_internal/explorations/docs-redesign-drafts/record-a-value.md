# Record a value

A test produces more than a pass or fail. There's the reading you judge, the reading you only want on file, the room temperature, and the voltage you set. TesterKit has one call for each, so that a year from now you can tell a reading that was checked from one that was only written down.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Pick the right one

| You want to | Use | Can fail the unit |
|---|---|---|
| Judge a reading against a limit | `verify` | Yes |
| Keep a reading without judging it | `measure` | No |
| Note something about the surroundings, or keep a waveform or image | `observe` | No |
| Record a signal the whole time, such as temperature during a soak | `stream` | No |
| Write down a setting you applied | `context.configure` | No |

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

`testerkit show` lists the readings and how each was judged. This is a bad board:

```text
Measurements:
  input_current: 0.42 A [done]  at vin=5
  v_rail: 3.05 V [failed]  limit 3.2 to 3.4  at vin=5
```

`input_current` is **done**: it's on file and nobody judged it. The room temperature and `vin` are saved with the **step**, which is one named use of a test. `testerkit show` prints it as `observed room_temp=23.4`, and the run's page has both under **Outputs** and **Inputs**.

`context.configure` writes the setting down. It doesn't change the supply; `psu.set_voltage` does. TesterKit can't see what you send to your own driver, so you tell it. In a [sweep](sweeps.md) you don't have to, because the swept values come from TesterKit and it saves them itself.

**Configure each setting once in a test.** Give `load` two values, with a reading after each, and both readings are saved with the second value. For [two conditions](../fundamentals/what-makes-results-comparable.md#the-same-conditions), use a sweep or two tests.

## Record first, judge last

A failed `verify` ends the test at that line. Nothing below it runs. Put the same two lines the other way round and the bad board gives you this:

```text
Measurements:
  v_rail: 3.05 V [failed]  limit 3.2 to 3.4
```

The input current was never measured, and it's the reading that would have told you whether the regulator is overloaded or dead. A good board has both, so you don't notice until you need it.

So record everything you want on file, then judge. When a test has two readings to judge and neither depends on the other, make them two tests.

## How `verify` and `measure` differ

Both save a number under a name. The rest follows from one fact: **`verify` judges by a limit and `measure` never judges.**

| | `verify` | `measure` |
|---|---|---|
| The reading is saved as | passed, failed or errored, or done without a limit | done, always |
| A value outside the limit | Ends the test | The test goes on |
| No limit anywhere | In `development` the reading is done, with a warning. In any other [phase](../fundamentals/phases.md) the step is [errored](../fundamentals/outcomes.md) | Fine |
| Nothing came back (`None`) | errored, and the test goes on | done, with an empty value |

**Don't give `measure` a limit.** It accepts one and doesn't judge by it. The reading says done, but today the step then says **passed**, whatever the value was. If you know the limit, you want `verify`.

## When the meter returns nothing

Some drivers return `None` when they get no reply, and `verify` can't judge that. An empty reading can print `PASSED` and still be saved as errored. See [When pytest and TesterKit disagree](../fundamentals/outcomes.md#when-pytest-and-testerkit-disagree). Better still, have your driver raise an error when it gets no reply.

## Name it for the person reading the results

Limits, charts and comparisons all find a reading by its name, so [a rename starts a new history](../fundamentals/what-makes-results-comparable.md#the-same-measurement).

- **Say what it is, not how you measured it:** `v_rail`, not `dmm_reading_2`.
- **Keep the name the same** in every test and on every bench.
- **Use each name once in a test.** Two readings called `v_rail` couldn't be told apart, so the second `verify` or `measure` stops the test. If they differ in a condition, such as the load, sweep that condition and keep the name. `observe` doesn't stop: it keeps only the last value, and the first one is gone.
- **Always give a unit.** `3.31` alone could be volts or amps. A unit TesterKit doesn't know is saved as you wrote it, with a warning.

## Good to know

- **A measurement is one number.** For a waveform, save it with `observe`, then `verify` a number you worked out from it, such as its overshoot. See [Waveforms](waveforms.md).
- **For text, or a yes or no, use `assert`.** To check a firmware version, save it with `observe` and compare it with `assert`. A wrong one fails the unit, but it has no limit, no trend and no Ppk.
- **`verify` can get its limit from** the call, the [sequence](sequences.md), a [profile](profiles.md) or the [part](limits-from-a-part-spec.md).
- **A value can belong to the whole run.** For something that's true from start to finish, such as the humidity that day, write `context.observe("humidity", 41, unit="%", level="run")`. `context.configure` takes `level="run"` too. The short form `observe(…)` doesn't. Today such a value shows only in an export. See [Test context](test-context.md#tell-it-something).

WAITS: a fix. Today, in an installed TesterKit, a step that only records readings without judging them is saved as passed, not done, and so is a run of nothing but such steps.

WAITS: issue 1 and the fix above. When they're in, a `measure` with a limit will leave the step done, and the paragraph about it goes.
