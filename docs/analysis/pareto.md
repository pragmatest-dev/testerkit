# Pareto

A [Pareto](https://en.wikipedia.org/wiki/Pareto_chart) is a list of what failed, most failures first: for example the step `ripple` with two failures, then `output_voltage` with one.

Yield says how many units fail. The Pareto says where, so you know what to look at first.

## Definition

You choose what the failures are grouped by:

| `--group-by` | A row is | Counted as failed |
|---|---|---|
| `part` (default) | a part number | failed and errored runs |
| `step` | a [step](../sequences/steps.md), one named part of a test | failed and errored attempts of the step |
| `measurement` | a measurement of a step, on one part, hostname and station definition; a step that a sequence calls twice has a row for each call | failed readings |

Without a sequence, tests with one name in different files have a row each by step and by measurement. By step, two rows that would read the same add the file, such as `test_voltage (tests/test_a.py)`.

`Rate` is the failed ones divided by all in the same row. The order follows the number of failures, not the rate.

## Counted runs

By part and by step, runs that have ended count, also those [without a reading](metrics.md#counted-runs). By measurement, all readings count, also those of a run that hasn't ended.

A stopped run is in the total, but isn't a failure. So is a skipped step. Only real values are ranked. By part, a run without a part number has no row, because such runs can be of different products. By step, it counts like any other. When this leaves nothing to rank although something failed, the command and the screen say so and name another grouping. Each attempt of a [retried](../tests/retries.md) step counts, so a step can be in the list although every run passed.

## Example

These are the ten boards from [Yield](yield.md#example). In 12 runs, `output_voltage` failed once. `ripple` failed once with a reading of 57.2 mV and errored once, because the multimeter didn't answer.

```text
$ testerkit metrics pareto --group-by step --test-phase production
#    Step (step_path)                          Failed   Total    Rate
----------------------------------------------------------------------
1    ripple                                         2      12   16.7%
2    output_voltage                                 1      12    8.3%
```

By hand, `ripple` is 2 of 12, or 16.7%.

```text
$ testerkit metrics pareto --group-by measurement --test-phase production
#    Measurement (step: name)                  Failed   Total    Rate
----------------------------------------------------------------------
1    output_voltage: v_rail                         1      12    8.3%
2    ripple: ripple                                 1      11    9.1%
```

The error left no reading, so `ripple` has 1 failure in 11 readings here.

## Interpretation

**Start with `step`,** which has the errors too. Then group by `measurement`. The difference between the tables isn't the number of errors: an attempt with two failed readings counts once by step and twice by measurement. `testerkit runs --outcome errored` lists the errored runs.

**One fault can fill several rows.** If a low supply voltage makes three later steps fail, each has its own row. A step that calls a sequence fails with it and has its own row too. [Diagnosis](diagnosis.md) looks at what the failed readings have in common.

**The same measurement can be listed more than once.** Each part, hostname and station definition has its own row. Rows of one part that would read the same end with their hostname and station definition, such as `(bench-pc · bench_01)`. Rows of different parts don't say which part, so select one with `--uut-part-number`.

**Steps with the same path are added together,** also from different parts. The [path](../sequences/steps.md#step-path) is the step's name, after the names of the steps that called its sequence.

## Screens and commands

- **Command line:** `testerkit metrics pareto` lists the first 10 rows. `--top-n` changes that.
- **[Metrics screen](../operator-ui/metrics.md):** the **Pareto** tab draws the first 15 as bars. The line is the running share of the failures in the bars shown, so it always ends at 100%.
- **[HTTP API](../reference/http-api.md) and [MCP tools](../reference/mcp-tools.md):** by measurement only, with the part, hostname and station definition of each row.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#pareto): the formulas.
- [Flaky tests](flaky-tests.md): steps that pass only after a retry.
