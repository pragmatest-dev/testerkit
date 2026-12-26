# Retest rate

The retest rate is the share of units that were run more than once. If 2 of 10 boards were tested again, it is 20%.

A retest takes time on the station, and it hides in final [yield](yield.md): a board that passes at the second try counts there like any other.

## Definition

- **Retest rate:** units with more than one run, divided by all units.
- **Average retests:** runs after the first, divided by all units. The command calls it `Avg Ret`.

Both are calculated for each part, station, [phase](../profiles/phases.md) and period.

A retest is a new run of the same unit. A [retry](../tests/retries.md) repeats a step inside a run and doesn't count.

## Counted runs

The rate counts [runs with at least one reading](metrics.md#counted-runs), whatever their outcome. It doesn't look at why a unit was run again: a passed board that is run a second time counts as retested too.

A run without a serial number is a unit of its own, so it never counts as a retest.

## Example

These are the ten boards from [Yield](yield.md#example). SN004 and SN007 were each run twice, the others once.

- Retest rate: 2 units of 10 = 20%
- Average retests: 2 extra runs / 10 units = 0.2

```text
$ testerkit metrics retest --test-phase production
Period          Serials  Retested    Rate  Avg Ret
--------------------------------------------------
2026-12-25           10         2   20.0%     0.2
```

## Reading the number

**A retest on another day isn't counted in a daily table.** The board then has one run on each day. Use `--period week` or `--period month` to include it. The same goes for a retest on another station, which has its own row.

**Units that run several sequences count as retested.** A [sequence](../sequences/sequences.md) is the file that lists the steps of a test. If every board runs one sequence for the board and another for the finished product, both under the same part number and serial number, on the same day and station, the rate is 100%.

**A high rate has different causes.** If retests mostly pass, compare the two readings of a board in [Failed units](failed-units.md#retest): the contact to the unit or the measurement may vary. If they fail again, the units are the more likely cause.

## Surfaces

- **Command line:** `testerkit metrics retest`.
- **[Metrics screen](../operator-ui/metrics.md):** the **Retest** tab, always by day.
- **[HTTP API](../reference/http-api.md):** `GET /api/metrics/retest`.

## Related pages

- [Comparable results](comparable-results.md#attempts-and-retests): how a retry, a retest and a sweep differ.
- [Metric definitions](../reference/metric-definitions.md#retest): the formulas.
