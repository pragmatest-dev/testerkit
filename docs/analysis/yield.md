# Yield

Yield is the share of units, or of runs, that passed. If 8 of 10 boards pass the first time they are tested, first-pass yield is 80%.

First-pass and final yield differ when units are tested again. If a board fails and passes a second test, final yield counts it as passed. First-pass yield still counts it as not passed.

## Definition

- **Attempt:** a run that passed, failed or errored. An errored run is an attempt that did not pass. A run that was stopped or is still running, and a run in which nothing was checked (`done`), is not an attempt.
- **[First-pass yield](https://en.wikipedia.org/wiki/First-pass_yield) (FPY):** units that passed on their first attempt, divided by all units.
- **Final yield:** units that passed on any attempt, divided by all units. A later failed or errored run does not take a pass back.
- **Total yield:** passed runs, divided by attempts.
- **Runs per unit:** attempts, divided by the units that have one.
- **[Rolled throughput yield](https://en.wikipedia.org/wiki/Rolled_throughput_yield) (RTY):** the yields of all steps, multiplied. A [step](../sequences/steps.md) is one named part of a test. Without a sequence, tests of one name in different files are different steps. TesterKit takes the yield of a step from all its attempts, retests included. A skipped step counts as not passed.
- **Yield trend:** total yield for each day, week or month, one line for each sequence.

## Counted runs

Yield counts every run, also one that saved no reading, such as a run that errored before its first one. [Metrics](metrics.md#counted-runs) says what the other numbers count.

**A test that only uses `measure` has no yield.** `measure` saves a reading without judging it, even with a limit, so a run of such tests is `done`, which is not an attempt. To judge a reading, use [`verify`](../tests/measurements.md).

## First attempt

**A unit's first attempt is its first ever** for that part, [phase](../profiles/phases.md) and [sequence](../sequences/sequences.md), the file that lists the steps of a test. Runs without a sequence are one group, `(no sequence)`.

**A filter chooses which first attempts count. It never makes one.** `--since`, `--until`, the hostname, the station definition, the lot and the profile pick the units whose first attempt they select, and the later attempts of these units count wherever and whenever they ran. A unit whose first attempt is outside them is in neither first-pass nor final yield. So a board that failed on one station and passed on a second is not a first pass on the second. To judge a station on its own runs, use total yield.

**A unit that went through several sequences or phases** counts as passed only if it passed in each of them.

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
| Final | 9 units of 10; SN007 never passed | 90.0% |
| Trend | 9 runs of 12 | 75.0% |
| Rolled throughput | 11/12 × 10/12 × 11/11 | 76.4% |

For rolled throughput yield, `output_voltage` passed in 11 of 12 runs and `ripple` in 10 of 12. `idle_current` ran only 11 times, because the error ended the last run before it.

The commands give the same numbers. Some columns are left out:

```text
$ testerkit metrics yield --test-phase production
Period       Part number Sequence  Runs  Pass  Fail    FPY  Final  Total  Runs/unit    RTY
2026-12-30   PB-100      board       12     9     2  80.0%  90.0%  75.0%       1.20  76.4%

$ testerkit metrics trend --test-phase production
Period         Hostname         Station definition Sequence          Total  Passed   Yield
-------------------------------------------------------------------------------------------
2026-12-30     BENCH-PC-001     bench_01           board                12       9   75.0%
```

Total yield is 9 passed runs of 12, and each of the 10 boards had 12 / 10 = 1.2 runs.

## Interpretation

**In a table with several rows, a unit is in the row of its first attempt.** If a board failed on Monday and passed on Tuesday, Monday counts it: not passed in first-pass yield, passed in final yield. So the final yield of a past day can still rise. Tuesday counts the run in total yield only. A row without a first attempt shows `N/A` for both.

**The Yield tab puts everything selected in one group.** A unit there must pass in every sequence and phase selected. When two or more sequences are in view, the table **Yield by sequence** shows each on its own.

**A step that never passed makes rolled throughput yield 0%.** That is a step that `failed` or `errored` and passed in no run. A step that nothing judged, such as one that is only `done` or `skipped`, is left out. A step that [calls a sequence](../sequences/steps.md) lowers it a second time when a step in that sequence fails. Look at the [Pareto](pareto.md) too.

**A [retry](../tests/retries.md) inside a run lowers no other yield than rolled throughput.** First-pass yield can be 100% although steps passed only on a second attempt.

## Screens and commands

The **Yield** tab of the [Metrics screen](../operator-ui/metrics.md) shows these yields. `testerkit metrics yield` prints them for each part, hostname, station definition, phase, sequence and day, and `trend` prints the trend. `--sequence-id` selects one sequence.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#yield): the formulas.
- [Defect rates](defect-rates.md): failures per million.
