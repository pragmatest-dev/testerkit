# Check line health

At the end you have today's yield beside that of earlier days, and know what fails most and which readings are close to a limit. You need saved runs of a line. [Metrics](metrics.md) explains what is counted.

The example is a line that tested ten boards, two of them twice, with simulated instruments. The commands only read saved results and don't touch the bench.

## Phase and dates

Start `testerkit serve` and open [**Metrics**](../operator-ui/metrics.md). Choose the [phase](../profiles/phases.md) your line saves its runs in, here `production`, and set **Since** to today.

In the terminal, give the same phase and day:

```bash
testerkit metrics summary --test-phase production --since 2026-12-25 --utc
```

`--utc` makes the command use [the date as you typed it](metrics.md#filters). Use the same options with the `metrics` commands below, where they are left out.

## Yield

```text
Period       Part     Station       Runs  Pass  Fail    FPY  Final    RTY     DPMO     DPPM  Avg(s)
2026-12-25   PB-100   BENCH-PC-001    12     9     2  80.0%  90.0%  76.4%    58824   250000     1.6
```

Start with first-pass yield, `FPY`: 8 of 10 boards passed their first run of the day. `Final` is higher, because one board passed when it was tested again.

**A board that failed yesterday and passes today counts here as passed on its first run.** For the true first run, choose a `--since` before the first test of these boards and read today's row. The rows above it are the earlier days to compare with.

**Yield Trend Over Time** on the **Yield** tab counts runs instead of units, so today it shows 75%, not 80%. Compare the trend only with itself: passed retests raise it.

**With few units, one board changes the yield a lot.** Here each board is 10%.

## Top failures

```text
$ testerkit metrics pareto --group-by step --test-phase production
#    Step (step_path)                          Failed   Total    Rate
----------------------------------------------------------------------
1    ripple                                         2      12   16.7%
2    output_voltage                                 1      12    8.3%
```

This is the **Pareto** tab, grouped by **Step**. Look at `ripple` first. Errors count here too, so list the runs of each kind:

```bash
testerkit runs --test-phase production --outcome failed --since 2026-12-25
testerkit runs --test-phase production --outcome errored --since 2026-12-25
```

Without `--utc`, `runs` starts the list at midnight in your time zone.

A failed run is about the board, or how it was measured: go on with [Failed units](failed-units.md). An errored run is about the bench or the test. `testerkit show` with its ID prints the error.

## Capability

```text
$ testerkit metrics ppk --test-phase production
Measurement              Characteristic   Pin            N       Mean      Sigma     Ppk      Pp
-----------------------------------------------------------------------------------------------
ripple                   -                -             11    36.4273     7.3870   0.612     N/A
v_rail                   -                -             12     3.2949     0.0400   0.790   0.833
i_idle                   -                -             11    12.1727     0.2533   3.720     N/A
```

This is the **Ppk** tab, lowest first. A measurement that has no failures but a low [Ppk](process-capability.md) is the next one likely to fail. Here the two lowest are the two that failed.

A measurement with fewer than 10 readings isn't listed. Early in the day, choose more days.

## Excluded runs

**Runs without a reading aren't in the yield.** If the multimeter stops answering before the first reading, all runs error and the yield table stays as it was. The same goes for a run that is stopped that early, or whose steps all fail before a reading.

Compare `Runs` in the yield table with the total of the Pareto by part, which counts all runs that have ended:

```text
$ testerkit metrics pareto --test-phase production
#    Part (uut_part_number)                    Failed   Total    Rate
----------------------------------------------------------------------
1    PB-100                                         3      12   25.0%
```

Compare when no run is in progress, because a running run is in `Runs` only and can hide a missing one. Add up `Runs` over all rows of the part. Here both are 12, so no ended run is missing.

If the Pareto has more, look through all runs of that day that didn't pass: list them with `--outcome` `failed`, `errored`, `terminated`, `aborted` and `done`. A part without a failed or errored run isn't in the Pareto.

## Related pages

- [Yield](yield.md): what first-pass and final yield count.
- [Pareto](pareto.md): group failures by part, step or measurement.
- [Time loss](time-loss.md): how much time the failures took.
