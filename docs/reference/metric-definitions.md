# Metric definitions

The formula of each metric, what it counts and what one row stands for. [Metrics](../analysis/metrics.md) explains the filters and phases that apply to all of them.

A unit is a part number and a serial number together. A run without a serial number is a unit of its own. A counted run has at least one reading, unless a table says otherwise. An attempt is a run that `passed`, `failed` or `errored`.

## Yield

Concept page: [Yield](../analysis/yield.md)

| Metric | Formula | Follows |
|---|---|---|
| First-pass yield (FPY) | units whose first attempt `passed` / units with their first attempt in the row | [First-pass yield](https://en.wikipedia.org/wiki/First-pass_yield) |
| Final yield | units that `passed` on any attempt / units with their first attempt in the row | |
| Total yield | `passed` runs / attempts | |
| Runs per unit | attempts / units with an attempt | |
| Rolled throughput yield (RTY) | product over all steps of: `passed` attempts / attempts with an outcome | [Rolled throughput yield](https://en.wikipedia.org/wiki/Rolled_throughput_yield) |
| Yield trend | total yield by day, week or month, for each sequence | |

- **Counts:** every run, with or without readings.
- **First attempt:** the unit's first ever, by start time, for its part number, serial number, phase and sequence. Runs without a sequence are one group. A run that `passed` later counts for final yield wherever and whenever it ran.
- **Filters:** the dates, station, lot and profile choose which first attempts count. They never turn a later attempt into a first one.
- **Several phases or sequences in one row:** a unit passed only if it passed in each of them.
- **RTY:** a skipped step counts as an attempt that didn't pass. A step that calls a sequence counts in addition to the steps in it. A step that `failed` or `errored` and never `passed` makes the product 0. A step without a `passed`, `failed` or `errored` attempt is left out of the product. If no step is left, RTY is empty.
- **One row for:** each part, station, phase, sequence and period. The Yield tab puts everything selected in one group, except the trend and the table by sequence.

## Defect rates

Concept page: [Defect rates](../analysis/defect-rates.md)

| Metric | Formula | Follows |
|---|---|---|
| DPMO | `failed` readings / readings × 1,000,000 | [Defects per million opportunities](https://en.wikipedia.org/wiki/Defects_per_million_opportunities), with one reading as one opportunity |

- **Counts:** readings with and without a limit, from all attempts.
- **Rounding:** to a whole number.
- **One row for:** each part, station, phase, sequence and period.

## Pareto

Concept page: [Pareto](../analysis/pareto.md)

| Grouped by | Failed | Total | One row for |
|---|---|---|---|
| `part` | `failed` and `errored` runs | runs that have ended, with or without readings | each part number |
| `step` | `failed` and `errored` attempts | attempts of the step, in runs that have ended | each step path; without a sequence, each step path and file |
| `measurement` | `failed` readings | readings | each part, station, step path and measurement name; without a sequence, a step is its path and file |

- **Rate:** failed / total. By step, skipped attempts are in the total.
- **Without a value:** a run without a part number has no row by part, and a step without a path has none by step.
- **Order:** most failures first; rows without a failure are left out. Follows the [Pareto chart](https://en.wikipedia.org/wiki/Pareto_chart).
- **Number of rows:** 10, or `--top-n`. The Metrics screen shows 15.

## Capability

Concept page: [Process capability](../analysis/process-capability.md)

| Metric | Formula | Follows |
|---|---|---|
| Ppk | the smaller of (high limit − mean) / 3σ and (mean − low limit) / 3σ | [Process performance index](https://en.wikipedia.org/wiki/Process_performance_index) |
| Pp | (high limit − low limit) / 6σ | the same |

- **σ:** the sample standard deviation of the readings in the row, divided by n − 1.
- **Counts:** of each unit that was measured more than once, its first reading ever for that row, phase and sequence; with `--readings last` its last, with `all` every one. Empty, `NaN` and infinite readings are left out before the first or last one is picked, and so are runs that haven't ended.
- **One limit:** Ppk uses that limit, and Pp is empty.
- **Empty:** without limits, or if σ is 0.
- **One row for:** each part, station, step, set of conditions, measurement name, characteristic, pin, unit and pair of limits, with at least 10 readings, or `--min-samples`.
- **Units:** readings and limits are converted to the unit of the latest reading. A unit that doesn't convert has a row of its own.
- **Order:** lowest Ppk first.

## Retest

Concept page: [Retest rate](../analysis/retest-rate.md)

| Metric | Formula |
|---|---|
| Retest rate | units with more than one attempt of the same sequence / units with their first attempt in the row |
| Average retests | further attempts of the same sequence / units with their first attempt in the row |

- **Counts:** attempts, with or without readings, on any day and at any station.
- **One row for:** each part, station, phase and period. A unit counts once, in the row of its first attempt. So the rate of a past day can rise when a unit is retested later.
- **Filters:** as for first-pass yield.

## Time

Concept pages: [Time loss](../analysis/time-loss.md), [Asset utilization](../analysis/asset-utilization.md)

| Metric | Formula |
|---|---|
| Total, pass, fail and error time | sum of (end − start) over all, `passed`, `failed` and `errored` runs |
| Average, shortest and longest run | of end − start |
| P95 | the 95th percentile of end − start, interpolated between two runs |
| Connected time | sum of (disconnected − connected) over the connections of an instrument |
| Share | connected time / connected time of all instruments in the table |

- **Counts:** for run times, every run that has ended, with or without readings. For connected time, each connection once, from those made between the start of the **Since** day and the end of the **Until** day, both in the time zone of the computer that runs `testerkit serve`; one without an end, or with an end after the **Until** day, counts until now or the end of that day, whichever is first.
- **One row for:** each part, station, phase and period. For connected time, each role and address.
