# Time loss

Time loss is the test time spent on runs that failed or errored. If a station tests for 19.3 s and 4.1 s of it went to such runs, that time is the loss.

A failure late in a long test costs more station time than one in the first step. Yield counts both the same.

## Definition

The time of a run is from its start to its end on the clock. Waiting for an answer from an operator during the run is included.

`testerkit metrics time-loss` adds up these times by outcome, for each part, station, [phase](../profiles/phases.md) and period:

| Column | Runs |
|---|---|
| `Total(s)` | all |
| `Pass(s)` | `passed` |
| `Fail(s)` | `failed` |
| `Error(s)` | `errored` |

The loss is `Fail(s)` plus `Error(s)`. TesterKit doesn't add them up for you.

`testerkit metrics summary` has the average time of a run as `Avg(s)`. With `--json` it also gives the shortest, the longest and the 95th percentile, the time that 95% of the runs stay under.

## Counted runs

Every run that has ended, also one without a reading, such as a run that errored before its first one. In this it differs from [yield](metrics.md#counted-runs). Runs with [another outcome](../runs/outcomes.md) are in the total only: `terminated`, for example, when you stopped the run, or `done` when nothing in it was checked.

## Example

These are the ten boards from [Yield](yield.md#example), with 12 runs:

| Runs | Seconds | Sum |
|---|---|---|
| 9 passed | 2.94, 1.54, 1.52, 1.55, 1.53, 1.52, 1.53, 1.53, 1.53 | 15.2 |
| 2 failed | 1.55, 1.55 | 3.1 |
| 1 errored | 1.03 | 1.0 |

```text
$ testerkit metrics time-loss --test-phase production
Period           Total(s)    Pass(s)    Fail(s)   Error(s)
----------------------------------------------------------
2026-12-25           19.3       15.2        3.1        1.0
```

The loss is 3.1 + 1.0 = 4.1 s, or 21% of the total. The average run took 19.3 / 12 = 1.6 s, as in the `Avg(s)` column of `summary`. The average hides that one passed run took 2.94 s; `summary --json` gives it as `max_duration_s`.

## Interpretation

**If the columns don't add up to the total,** the rest went to runs that were stopped or ended as `done`.

**Passed retests aren't a loss here.** The second run of SN004 is in `Pass(s)`, although a good first test would have made it unnecessary. The [retest rate](retest-rate.md) shows such runs.

**Time between runs is missing,** such as changing the board.

**`Avg(s)` of `summary` counts only runs with a reading.** Where some runs have none, the total here divided by the number of runs differs from it.

## Screens and commands

- **Command line:** `testerkit metrics time-loss`, and `summary` for the times of a run.
- **[Metrics screen](../operator-ui/metrics.md):** the **Time loss** tab, by day. The average, shortest, longest and 95th percentile (P95) are on the **Yield** tab.
- **[HTTP API](../reference/http-api.md):** `GET /api/metrics/time-loss`.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#time): the formulas.
- [Asset utilization](asset-utilization.md): how long instruments are connected.
