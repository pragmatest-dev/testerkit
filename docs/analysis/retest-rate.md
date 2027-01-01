# Retest rate

The retest rate is the share of units that were run more than once. If 2 of 10 boards were tested again, it is 20%.

A retest takes time on the station, and it hides in final [yield](yield.md): a board that passes at the second try counts there like any other.

## Definition

- **Retest rate:** units with more than one run of the same [sequence](../sequences/sequences.md), the file that lists the steps of a test, divided by all units.
- **Average retests:** further runs of the same sequence, divided by all units. The command calls it `Avg retests`.

A retest is a new run of the same unit with the same sequence, on any day and at any station. A [retry](../tests/retries.md) repeats a step inside a run and doesn't count. A unit that ran two sequences once each is not retested. Runs without a sequence are one group.

Both are calculated for each part, hostname, station definition, [phase](../profiles/phases.md) and period.

## Counted runs

**The rate counts [attempts](yield.md#definition):** runs that passed, failed or errored, also without a reading. A run that you stopped is not an attempt. It doesn't look at why a unit was run again: a passed board that is run a second time counts as retested too.

Runs [without a serial number](metrics.md#unit-of-counting) never count as retests.

## Rows and filters

**A unit is in the row of its first run:** that run's hostname, station definition and period. It counts there once, however many sequences it ran, and its later runs count wherever and whenever they ran. **So the rate of a past day can rise** when a board is retested later.

`--since`, `--until`, the hostname, the station definition, the lot and the profile choose units by their first run, as for [first-pass yield](yield.md#first-attempt).

## Example

These are the ten boards from [Yield](yield.md#example). SN004 and SN007 were each run twice with the same sequence, the others once.

- Retest rate: 2 units of 10 = 20%
- Average retests: 2 extra runs / 10 units = 0.2

```text
$ testerkit metrics retest --test-phase production
Period         Hostname         Station definition    Units  Retested    Rate  Avg retests
------------------------------------------------------------------------------------------
2026-12-30     BENCH-PC-001     bench_01                 10         2   20.0%          0.2
```

## Interpretation

**A high rate has different causes.** If retests mostly pass, compare the two readings of a board in [Failed units](failed-units.md#retest): the contact to the unit or the measurement may vary. If they fail again, test a board that is known to be good on the same station. If it fails too, the cause is the bench.

## Screens and commands

- **Command line:** `testerkit metrics retest`.
- **[Metrics screen](../operator-ui/metrics.md):** the **Retest** tab, always by day.
- **[HTTP API](../reference/http-api.md):** `GET /api/metrics/retest`.

## Related pages

- [Comparable results](comparable-results.md#attempts-and-retests): how a retry, a retest and a sweep differ.
- [Metric definitions](../reference/metric-definitions.md#retest): the formulas.
