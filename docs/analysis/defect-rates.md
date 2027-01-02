# Defect rates

A defect rate is the number of failures per million chances to fail. If 2 of 34 readings fail, that is 58,824 per million.

A yield in percent has few digits left when almost everything passes: 99.99% and 99.98% look alike, but are 100 and 200 failures per million. If a tenth of your units fail, [yield](yield.md) is easier to read.

## Definition

**[Defects per million opportunities](https://en.wikipedia.org/wiki/Defects_per_million_opportunities) (DPMO):** failed readings, divided by all readings, times a million. An opportunity is one saved reading.

## Counted runs

DPMO counts readings, also from runs that haven't ended:

- A reading without a limit counts as an opportunity, although it can't fail.
- Each attempt of a [retried](../tests/retries.md) step counts, with all its readings.
- An error isn't a defect. A reading that was never taken isn't an opportunity.

## Example

These are the ten boards from [Yield](yield.md#example), with 12 runs. Each run takes three readings, except the last one of SN007, which errored after the first.

| Rate | By hand | Result |
|---|---|---|
| DPMO | 11 × 3 + 1 = 34 readings, 2 failed: 2 / 34 × 1,000,000 | 58,824 |

```text
$ testerkit metrics yield --test-phase production
Period       Part number Runs  Pass  Fail     DPMO
2026-12-30   PB-100        12     9     2    58824
```

Some columns are left out.

## Interpretation

**DPMO falls when you add readings.** If each run also saved ten temperatures without a limit, the same two failures would be divided by many more readings. Compare DPMO only between runs of the same test.

**DPMO isn't the share of bad boards.** For that, use [yield](yield.md).

## Screens and commands

DPMO is a card on the **Yield** tab of the [Metrics screen](../operator-ui/metrics.md) and a column of `testerkit metrics yield`. The card **Total Failures** beside it counts failed runs only, not errored ones.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#defect-rates): the formulas.
- [Pareto](pareto.md): which readings the failures are in.
