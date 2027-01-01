# Process capability

Process capability compares how much a reading varies from unit to unit with the room its limits leave. TesterKit calculates Ppk and Pp: a Ppk of 1 means that the average is three standard deviations away from the nearer limit.

Yield changes only when a unit fails. Ppk falls as the readings spread or move towards a limit, also while every unit still passes.

## Definition

The standard deviation, sigma, is that of all readings together.

- **[Ppk](https://en.wikipedia.org/wiki/Process_performance_index):** the distance from the average to the nearer limit, divided by 3 sigma. With only one limit, that limit is used.
- **Pp:** the distance between the limits, divided by 6 sigma. It ignores where the average is, and needs both limits.

Cpk is a different number: it uses the variation inside small groups of readings. TesterKit doesn't calculate it.

## Counted runs

Ppk uses every reading that is a number, also from failed runs, from the runs that have ended. An empty, NaN or infinite reading is not used, and it doesn't take the place of the unit's next reading.

**One reading of each unit counts in a row.** When a unit was measured again, by a [retry](../tests/retries.md) or by another run, only its first reading counts. Capability numbers assume readings that don't depend on each other, and keeping the last reading of a unit mostly keeps the passes. A unit's first reading is its first ever for that part, phase and [sequence](../sequences/sequences.md), so a date or station filter never makes a later reading the first one.

The first reading is taken for each phase and sequence. When you select several, a unit that ran in two of them counts once for each, also in the same row.

Limits are part of a row, so a unit that is measured again under changed limits also counts in the row of the new limits, with its first reading under them. Such a row can hold mostly retests, for example the failed units that were run again after a limit was widened. Its Ppk then describes those units and not your production.

Choose other readings with `--readings`, or **Readings of each unit** on the screen:

| Choice | Readings of a unit that count |
|---|---|
| `first`, the default | the first one |
| `last` | the last one |
| `all` | every one |

The result names the choice, and `Left out` counts the readings of each row that weren't used.

**Each step and set of conditions has its own row.** Readings go into one row if they have the same part, hostname, station definition, step, conditions, measurement name, [characteristic](../parts/characteristics.md), pin, unit and limits. The conditions are the inputs the reading was taken at, such as each load of a [sweep](../tests/sweeps.md). A characteristic is the property of the part that was measured. A row needs at least 10 readings, or as many as you set with `--min-samples`. A row with fewer isn't in the table, even if one of them failed. An input that is different every time, such as a time of day, gives every reading its own row.

Readings and limits are converted to the unit of the latest reading first, so 3301 mV and 3.3 V are in one row, in the unit that the `Unit` column names. A reading in a unit that doesn't [convert](../reference/units.md), such as A among volts, has a row of its own. A reading without a unit goes with the others if they are all of one quantity. [`testerkit history`](diagnosis.md) converts in the same way.

## Example

These are the ten boards from [Yield](yield.md#example). `v_rail` has 12 readings with the limits 3.2 and 3.4 V. SN004 and SN007 were measured twice, so 10 readings count, each unit's first. Their average is 3.2846 V and sigma is 0.0432 V.

- To the low limit: (3.2846 − 3.2) / (3 × 0.0432) = 0.65
- To the high limit: (3.4 − 3.2846) / (3 × 0.0432) = 0.89
- Pp: (3.4 − 3.2) / (6 × 0.0432) = 0.77

Ppk is the smaller of the first two, 0.65:

```text
$ testerkit metrics ppk --test-phase production
Measurement              Characteristic   Pin        Unit       N Left out       Mean      Sigma     Ppk      Pp Hostname         Station definition  Step, conditions
---------------------------------------------------------------------------------------------------------------------------------------------------------------------
ripple                   -                -          mV        10        1    38.9600     7.4897   0.491     N/A BENCH-PC-001     bench_01            ripple, (no inputs)
v_rail                   -                -          V         10        2     3.2846     0.0432   0.652   0.771 BENCH-PC-001     bench_01            output_voltage, (no inputs)
i_idle                   -                -          mA        10        1    12.1000     0.2160   4.475     N/A BENCH-PC-001     bench_01            idle_current, (no inputs)
Readings of each unit: first.
```

The lowest Ppk comes first. `ripple` is in mV with a high limit of 50 mV, and `i_idle` is the idle current in mA with a high limit of 15 mA. Without a low limit they have no Pp.

## Interpretation

**The Metrics screen colors Ppk** green from 1.33, orange from 1.0 and red below. The color doesn't consider the number of readings, so check `N` first.

**Ppk far below Pp means that the average is off center.** Here they are close, so centering the average would change little.

**One reading can decide the number.** The failed 3.17 V reading of SN004 causes most of the spread of `v_rail`. Look at the readings in [Explore measurements](explore-measurements.md) and find out why it happened. It belongs in the Ppk unless you have shown that the measurement was wrong.

**10 readings are few.** The [NIST handbook](https://www.itl.nist.gov/div898/handbook/pmc/section1/pmc16.htm) gives about 50 independent readings as large enough.

**`N/A` for Ppk** means that there is no limit or that all readings are equal.

## Screens and commands

- **Command line:** `testerkit metrics ppk`. `--readings` chooses the readings of each unit. `--json` adds the part, hostname, station definition, limits and code of the conditions of each row.
- **[Metrics screen](../operator-ui/metrics.md):** the **Ppk** tab lists the 15 lowest, always with at least 10 readings.
- **[HTTP API](../reference/http-api.md):** `GET /api/metrics/ppk`.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#capability): the formulas.
- [Guardbands](../limits/guardbands.md): limits tighter than the specification.
