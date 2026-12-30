# Yield

Yield is the share of units, or of runs, that passed. If 8 of 10 boards pass the first time they are tested, first-pass yield is 80%.

First-pass and final yield differ when units are tested again. If a board fails and passes a second test, final yield counts it as passed. First-pass yield still counts it as not passed.

## Definition

- **[First-pass yield](https://en.wikipedia.org/wiki/First-pass_yield) (FPY):** units whose first run passed, divided by all units.
- **Final yield:** units whose last run passed, divided by all units.
- **[Rolled throughput yield](https://en.wikipedia.org/wiki/Rolled_throughput_yield) (RTY):** the yields of all steps, multiplied. A [step](../sequences/steps.md) is one named part of a test. Without a sequence, tests of one name in different files are different steps. TesterKit takes the yield of a step from all its attempts, retests included. A skipped step counts as not passed.
- **Yield trend:** runs that passed, divided by all runs, for each day, week or month.

## Counted runs

Yield counts [runs with at least one reading](metrics.md#counted-runs). Only `passed` counts as passed. Errored, stopped and running runs count as not passed, and so do runs in which nothing was checked (`done`).

**A test that only uses `measure` lowers the yield.** `measure` saves a reading without judging it, even with a limit, so a run of such tests is `done`. To judge a reading, use [`verify`](../tests/measurements.md).

The first and the last run are the first and last among the runs you selected. They are looked for separately in each [phase](../profiles/phases.md) and [sequence](../sequences/sequences.md), the file that lists the steps of a test.

## Example

Ten boards were tested, SN001 to SN010. Each run has three steps with one reading each: `v_rail` in `output_voltage`, `ripple` in `ripple` and `i_idle` in `idle_current`. These boards didn't pass at first, and were tested again:

| Board | First run | Second run |
|---|---|---|
| SN004 | `failed`: `v_rail` read 3.17 V, limit 3.2 to 3.4 V | `passed` |
| SN007 | `failed`: `ripple` read 57.2 mV, limit 50 mV | `errored`: the multimeter didn't answer in `ripple` |

The other eight passed on their only run. That is 12 runs of 10 units:

| Yield | By hand | Result |
|---|---|---|
| First-pass | 8 units of 10 | 80.0% |
| Final | 9 units of 10; SN007 is missing | 90.0% |
| Trend | 9 runs of 12 | 75.0% |
| Rolled throughput | 11/12 × 10/12 × 11/11 | 76.4% |

For rolled throughput yield, `output_voltage` passed in 11 of 12 runs and `ripple` in 10 of 12. `idle_current` ran only 11 times, because the error ended the last run before it.

The commands give the same numbers. Some columns are left out:

```text
$ testerkit metrics summary --test-phase production
Period       Part     Runs  Pass  Fail    FPY  Final    RTY
2026-12-25   PB-100     12     9     2  80.0%  90.0%  76.4%

$ testerkit metrics trend --test-phase production
Period          Total  Passed   Yield
--------------------------------------
2026-12-25         12       9   75.0%
```

## Interpretation

**The last run decides final yield.** If a unit passed and a later run errors or is stopped, the unit no longer counts as passed.

**Dates and stations can change which run is first.** A board that failed on one station and passed on a second has a first-pass yield of 100% if you select only the second. The same happens if the date range starts after the failure.

**In a table with several rows, a unit's first run belongs to one row.** If a board failed on Monday and passed on Tuesday, both yields of Monday count it as not passed, because its last run isn't in Monday's row. Tuesday counts it in final yield only. If a row has no first runs, FPY is `N/A`.

**Select one part and one phase on the Yield tab.** The tab puts everything selected in one group. A board that fails in one phase and passes its first run in another counts there as passed, and two parts with the same serial number count as one unit. `summary` has a row for each part and phase.

**Several sequences hide failures,** in the command too. If one unit runs two sequences, passing the first run of either is enough for first-pass yield, and passing the last run of either for final yield. There is no filter for the sequence.

**A step that never passed makes rolled throughput yield 0%.** That is a step that `failed` or `errored` and passed in no run. A step that nothing judged, such as one that is only `done` or `skipped`, is left out. A step that [calls a sequence](../sequences/steps.md) lowers it a second time when a step in that sequence fails. Look at the [Pareto](pareto.md) too.

**A [retry](../tests/retries.md) inside a run lowers no other yield than rolled throughput.** First-pass yield can be 100% although steps passed only on a second attempt.

## Screens and commands

The **Yield** tab of the [Metrics screen](../operator-ui/metrics.md) shows these yields. `testerkit metrics summary` prints the first three for each part, station, phase and day, and `trend` prints the trend. To get the screen's number from the command, select one part, station and phase, and a period that holds all the runs.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#yield): the formulas.
- [Defect rates](defect-rates.md): failures per million.
