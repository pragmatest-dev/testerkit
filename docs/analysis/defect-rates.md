# Defect rates

A defect rate is the number of failures per million chances to fail. If 2 of 34 readings fail, that is 58,824 per million.

A yield in percent has few digits left when almost everything passes: 99.99% and 99.98% look alike, but are 100 and 200 failures per million. If a tenth of your units fail, [yield](yield.md) is easier to read.

## Definition

- **[Defects per million opportunities](https://en.wikipedia.org/wiki/Defects_per_million_opportunities) (DPMO):** failed readings, divided by all readings, times a million. An opportunity is one saved reading.
- **Defective parts per million (DPPM):** failed and errored runs, divided by all runs, times a million.

**DPPM counts runs here, although the name says parts.** A board that fails twice counts twice.

## Counted runs

Both use [runs with at least one reading](metrics.md#counted-runs). For DPMO:

- A reading without a limit counts as an opportunity, although it can't fail.
- Each attempt of a [retried](../tests/retries.md) step counts, with all its readings.
- An error isn't a defect. A reading that was never taken isn't an opportunity.

For DPPM, a run that was stopped or is still running counts as a run, but not as a defective one.

## Example

These are the ten boards from [Yield](yield.md#example), with 12 runs. Each run takes three readings, except the last one of SN007, which errored after the first.

| Rate | By hand | Result |
|---|---|---|
| DPMO | 11 × 3 + 1 = 34 readings, 2 failed: 2 / 34 × 1,000,000 | 58,824 |
| DPPM | 12 runs, 2 failed and 1 errored: 3 / 12 × 1,000,000 | 250,000 |

```text
$ testerkit metrics summary --test-phase production
Period       Part     Runs  Pass  Fail     DPMO     DPPM
2026-12-25   PB-100     12     9     2    58824   250000
```

Some columns are left out.

## Interpretation

**DPMO falls when you add readings.** If each run also saved ten temperatures without a limit, the same two failures would be divided by many more readings. Compare DPMO only between runs of the same test.

**DPPM isn't the share of bad boards.** Here one board of ten ended without a pass, which is 100,000 per million. DPPM is 250,000, because it also counts the failed first runs of SN004 and SN007. It can be lower than the share of boards that failed at first, because passed retests add runs.

**Small numbers of runs give large rates.** If one more of the 12 runs had failed, DPPM would be 83,333 higher.

## Screens and commands

DPMO and DPPM are cards on the **Yield** tab of the [Metrics screen](../operator-ui/metrics.md) and columns of `testerkit metrics summary`. The card **Total Failures** beside them counts failed runs only, not errored ones.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#defect-rates): the formulas.
- [Pareto](pareto.md): which readings the failures are in.
