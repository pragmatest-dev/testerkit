# Explore measurements

One run tells you what a reading was. The **Measurements** screen shows how that reading varies: over conditions, days, stations and units.

Use it when nothing has failed yet and you want to know how close you are, or when you have a pile of characterization data and need to choose limits.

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

**A cell never mixes conditions or limits.** If you changed the limits last week, you get two cells for the same load. That's why this screen, and not an average, is the place to judge a swept test.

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
| Is it drifting? | **Trend**: one cell a day. Choose a condition first, such as `load=2` |
| Is one bench different? | **Stations** |
| What about two conditions together, such as load and temperature? | **Panels by** the second one |
| Which unit was that? | Click the cell, then **All days**. Each reading is listed with its serial number. Click one to open its run |

A button that is grey doesn't apply to this data. Hold the mouse over it to see why.

## From characterization to limits

Before limits exist, record with the same `verify` line in a phase that [doesn't demand a limit](../fundamentals/phases.md#why-the-limit-rule-can-be-turned-off). Then read the mean and the standard deviation (Std) here.

How far from the mean should a limit be? A common target is a Ppk of 1.33, which puts it 4 standard deviations away. At 1 A:

```text
4 × 0.00211 = 0.0084
3.3 - 0.0084 = 3.2916 V
3.3 + 0.0084 = 3.3084 V
```

These limits say "like the boards I measured", not "good enough for the customer". Three checks before you use them:

1. **They must be inside the spec.** If they aren't, the design or the process has a problem that a limit can't fix.
2. **Ten boards are few.** The standard deviation of ten can easily be a third too low or too high. Use 30 or more, from several lots.
3. **The meter is in there too.** Measure one board ten times. If that spread is a large part of the total, better equipment comes before tighter limits.

[Yield and metrics](yield-and-metrics.md#ppk-how-much-room-is-left) explains Ppk.

## Good to know

- **`5` and `5.0` are two conditions.** Write the values of a sweep the same way every time.
- **A renamed step or reading starts a new history.** The old one stays under its old name.
- **Days are the station's own.** A run counts on the day it started where the bench is.
- **The address of the page holds your choices.** Copy it to show somebody the same view.

Every control is in the [Measurements reference](../../reference/operator-ui/measurements.md).

WAITS: phases. Today a `verify` without a limit is errored in `development` too.
