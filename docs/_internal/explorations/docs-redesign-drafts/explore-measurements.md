# Explore measurements

One run tells you what a reading was. The **Measurements** screen shows how that reading varies: over conditions, days, stations and units.

Use it when nothing has failed yet and you want to know how close you are, or when you have a pile of characterization data and need to choose limits.

> **Draft note, remove before publishing.** The text was checked on 0.7.2, 2026-12-23. The screen was not opened again on main `e48fa091`.

## See one reading at every condition

Say a 3.3 V output is measured at a load of 0, 1 and 2 A, and ten boards have been tested. The limits are 3.2 to 3.4 V. Open **Measurements** and choose `v_out`.

The chart draws one **cell** for each load: a bar from the lowest to the highest reading, a box one standard deviation either side of the mean, and dashes at the limits. The table below it lists the same cells, worst first:

| Input set | n | Mean | Std | Min | Max | Failed | Margin (V) | Limits |
|---|---|---|---|---|---|---|---|---|
| load=2 | 10 | 3.22 | 0.00211 | 3.218 | 3.222 | 0 | 0.018 | 3.2 … 3.4 |
| load=0 | 10 | 3.38 | 0.00211 | 3.378 | 3.382 | 0 | 0.018 | 3.2 … 3.4 |
| load=1 | 10 | 3.3 | 0.00211 | 3.298 | 3.302 | 0 | 0.098 | 3.2 … 3.4 |

Every board passed. But the output drops 160 mV from no load to full load, and at both ends only 18 mV is left.

**Margin** is the room left between the most extreme reading and the nearest limit. For 2 A, the lowest reading is 3.218 V and the low limit 3.2 V, so 0.018 V. A negative margin means a reading was outside.

**A cell never mixes [conditions](../fundamentals/what-makes-results-comparable.md#the-same-conditions) or limits.** If you changed the limits last week, you get two cells for the same load. That's why this screen, and not an average, is the place to judge a swept test.

## What is counted

| | |
|---|---|
| Counted | Every reading of the last 90 days that has a value. **Since** and **Until** change the dates |
| Left out | Attempts that a [retry](../build-tests/retries.md) replaced, unless you switch on **Include retried attempts** |
| Left out | `development` runs, when the reading also has runs in another [phase](../fundamentals/phases.md). A **development hidden** chip says so. Click it to include them |
| Left out | Runs that haven't finished |

## Ask other questions

| Question | Choose |
|---|---|
| Is it drifting? | **Trend**: one cell a day. Choose a condition first, such as `load=2`. A pattern within the day, such as a cold bench in the morning, doesn't show |
| [Is one bench different?](../fundamentals/how-far-to-trust-a-result.md#do-two-stations-agree) | **Stations** |
| What about two conditions together, such as load and temperature? | **Panels by** the second one |
| Which unit was that? | Click the cell, then **All days**. Each reading is listed with its serial number. Click one to open its run |

A button that is grey doesn't apply to this data. Hold the mouse over it to see why.

**Look at the trend while everything still passes.** Readings that walk towards a limit are a warning before the first failure. TesterKit doesn't raise it for you.

## From characterization to limits

Before limits exist, record with the same `verify` line in a phase that [doesn't demand a limit](../fundamentals/phases.md#why-the-limit-rule-can-be-turned-off). Then read the mean and the standard deviation (Std) here.

How far from the mean should a limit be? A common target is a Ppk of 1.33, which puts it 4 standard deviations away. At 1 A:

```text
4 × 0.00211 = 0.0084
3.3 - 0.0084 = 3.2916 V
3.3 + 0.0084 = 3.3084 V
```

[Such a limit doesn't promise a good board](../fundamentals/where-a-limit-comes-from.md#a-limit-you-dont-have-yet), so three checks before you use it:

1. **It must be inside the spec.**
2. **Ten boards are few.** Use 30 or more, from several lots. See [When you can't trust a Ppk](yield-and-metrics.md#when-you-cant-trust-a-ppk).
3. **The meter is in there too.** Measure one board ten times. If that spread is a large part of the total, [get a better meter](../fundamentals/how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit) before tighter limits.

## Good to know

- **`5` and `5.0` are two conditions.** Write the values of a sweep the same way every time.
- **A renamed step or reading [starts a new history](../fundamentals/what-makes-results-comparable.md#the-same-measurement).**
- **A line between two cells isn't a measurement.** **Connect** draws one if you ask for it. Nobody measured what lies between two values of a sweep.
- **Days are the station's own.** A run counts on the day it started where the bench is.
- **The address of the page holds your choices.** Copy it to show somebody the same view.

Every control is in the [Measurements reference](../reference/operator-ui/measurements.md).
