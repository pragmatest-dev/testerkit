# Check line health

At the end you have today's yield beside that of earlier days, and know what fails most and which readings are close to a limit. You need saved runs of a line. [Metrics](metrics.md) explains what is counted.

The example is a line that tested ten boards, two of them twice, without real instruments. The commands only read saved results and don't touch the bench.

## Phase and dates

Start `testerkit serve` and open [**Metrics**](../operator-ui/metrics.md). Choose the [phase](../profiles/phases.md) your line saves its runs in, here `production`, and set **Since** to today.

In the terminal, give the same phase and day:

```bash
testerkit metrics yield --test-phase production --since 2026-12-30
```

The command starts at [midnight in your time zone](metrics.md#filters). Use the same options with the `metrics` commands below, where they are left out.

## Yield

```text
Period       Part number Hostname      Station definition  Sequence  Runs  Pass  Fail    FPY  Final  Total Runs/unit    RTY     DPMO  Avg(s)
2026-12-30   PB-100      BENCH-PC-001  bench_01            board       12     9     2  80.0%  90.0%  75.0%      1.20  76.4%    58824     1.6
```

Start with first-pass yield, `FPY`: 8 of 10 boards passed their first run. `Final` is higher, because one board passed when it was tested again.

**A board that was first tested yesterday is in yesterday's row,** also when you test it again today. Choose an earlier `--since` to see the days to compare with.

**Total yield over time** on the **Yield** tab counts runs instead of units, so today it shows 75%, not 80%. Compare the trend only with itself: passed retests raise it.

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
testerkit runs --test-phase production --outcome failed --since 2026-12-30
testerkit runs --test-phase production --outcome errored --since 2026-12-30
```

A failed run is about the board, or how it was measured: go on with [Failed units](failed-units.md). An errored run is about the bench or the test. `testerkit show` with its ID prints the error.

## Capability

```text
$ testerkit metrics ppk --test-phase production
Measurement              Characteristic   Pin        Unit       N Left out       Mean      Sigma     Ppk      Pp Hostname         Station definition  Step, conditions
---------------------------------------------------------------------------------------------------------------------------------------------------------------------
ripple                   -                -          mV        10        1    38.9600     7.4897   0.491     N/A BENCH-PC-001     bench_01            ripple, (no inputs)
v_rail                   -                -          V         10        2     3.2846     0.0432   0.652   0.771 BENCH-PC-001     bench_01            output_voltage, (no inputs)
i_idle                   -                -          mA        10        1    12.1000     0.2160   4.475     N/A BENCH-PC-001     bench_01            idle_current, (no inputs)
Readings of each unit: first.
```

This is the **Ppk** tab, lowest first. A measurement that has no failures but a low [Ppk](process-capability.md) is the next one likely to fail. Here the two lowest are the two that failed.

A row with fewer than 10 readings isn't listed, and one reading of each unit counts in it. Early in the day, choose more days.

## Runs that are not attempts

A run that was stopped, or in which nothing was checked, is in `Runs` but not in the yields. A run that errored before its first reading is counted, as not passed.

List the runs of the day with `--outcome` `terminated`, `aborted` and `done`. `yield --json` gives `units_without_attempt`, the boards that have no run that counts.

## Related pages

- [Yield](yield.md): what first-pass and final yield count.
- [Pareto](pareto.md): group failures by part, step or measurement.
- [Time loss](time-loss.md): how much time the failures took.
