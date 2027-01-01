# Explore measurements

At the end you know how one reading varies across units, conditions and days, and how much room is left to its limits. You need saved runs and the operator UI, which `testerkit serve` starts.

The example is `v_rail`, the 3.3 V supply rail of a board. A [sweep](../tests/sweeps.md) measured it at three input voltages, `vin`. The readings were made without real instruments.

## Selection

Open [**Measurements**](../operator-ui/measurements.md) and choose `v_rail`. Choose the part too: products with the same step and measurement names are otherwise drawn together. You can also narrow the readings by hostname, station definition, [phase](../profiles/phases.md) (the stage of testing), outcome and date.

By default, the screen leaves these out:

- readings older than 90 days; set **Since** for more
- runs that haven't ended
- `development` runs, if the measurement also has runs in another phase; choose the phase to see them
- [rehearsals](../profiles/rehearsals.md), always, also when you choose their phase
- attempts of a sweep that a [retry](../tests/retries.md) replaced; switch on **Include retried attempts** to see them

## Conditions

The **Conditions** view has `vin` on the X axis. Readings with [the same conditions](comparable-results.md#same-conditions) and the same limits form a cell. For each cell, the chart draws:

- a bar from the lowest to the highest reading, or a dot for a single one
- a box one standard deviation above and below the average
- dashes at the limits, and a red count if readings failed

The legend orders the other conditions by their values, so a load of 2 A comes before 10 A. With the same data and settings, each series keeps its colour and place in the legend when you reload the page.

There are eight colours. From the ninth colour group on, a colour repeats, and its boxes are dashed outlines.

The table below the chart lists the cells, worst first. Some are left out here:

| Input set | n | Mean | Std | Min | Max | Failed | Margin (V) | Limits |
|---|---|---|---|---|---|---|---|---|
| vin=4.5 | 10 | 3.2615 | 0.0478 | 3.17 | 3.31 | 1 | -0.03 | 3.2 … 3.4 |
| vin=4.5 | 1 | 3.232 | 0 | 3.232 | 3.232 | 1 | -0.018 | 3.25 … 3.4 |
| vin=5.5 | 10 | 3.3131 | 0.00152 | 3.311 | 3.316 | 0 | 0.084 | 3.2 … 3.4 |
| vin=5 | 10 | 3.3081 | 0.0026 | 3.304 | 3.312 | 0 | 0.088 | 3.2 … 3.4 |

`n` is the number of readings. **Margin** is the distance from the most extreme reading to the nearer limit, and is negative if a reading was outside. Here the rail varies most at 4.5 V. With one reading, `Std` is 0 and says nothing about the spread.

The second row is a run after the low limit was raised to 3.25 V. Readings with different limits are never in one cell.

A command prints the cells as text, with separate lines for each part, hostname, station definition, phase and outcome. The output is shortened to the rows for 4.5 V and to some columns:

```bash
testerkit input-set-cells --step-path rail_across_input --measurement-name v_rail --since 2026-12-25
```

```text
uut_part_number  measurement_outcome  n  mean        vmin   vmax   limit_low  limit_high
---------------  -------------------  -  ----------  -----  -----  ---------  ----------
PB-100           failed               1  3.232       3.232  3.232  3.25       3.4
PB-100           passed               9  3.27166667  3.224  3.31   3.2        3.4
PB-100           failed               1  3.17        3.17   3.17   3.2        3.4
```

## Distribution

Click a row, then **All days**. A box plot shows the median, the quartiles and the two extremes of the cell's readings, with its limits as lines.

To see if stations or parts differ, set **Group by**, which splits each cell.

## Trend

The **Trend** view draws one cell for each day and outcome, unless you choose another **Group by**. If the measurement has several sets of conditions, it first asks you to choose a value, such as 4.5 for `vin`. With more than ten sets left, it draws nothing and asks you to choose more values.

The days are those of the station, not of your browser.

## Raw values

The charts draw cells, not single readings. The readings are in the list below the box plot, here for 4.5 V with some rows and columns left out:

| Run started | UUT | Value | Outcome |
|---|---|---|---|
| 2026-12-25 22:45:31 | SN007 | 3.24 | passed |
| 2026-12-25 22:45:33 | SN008 | 3.17 | failed |
| 2026-12-25 22:45:36 | SN008 | 3.31 | passed |

UUT is the serial number of the unit under test. **Include input / output values** adds a column, such as a recorded temperature. Click a row to open its run.

## Related pages

- [Process capability](process-capability.md): compare the spread with the limits.
- [Diagnosis](diagnosis.md): what goes with a failed reading.
- [MCP tools](../reference/mcp-tools.md): the same readings for an AI agent.
