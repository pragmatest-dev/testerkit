# Metrics

The Metrics screen shows how a product or a line is doing over many runs. Open it at `/metrics`.

![The Pareto tab grouped by step, with bars for the failed and errored steps and a line for the cumulative percentage](../_assets/operator-ui/metrics.png)

## Contents

| Tab | Content |
|---|---|
| **Yield** | First pass yield, final yield, rolled throughput yield (RTY), runs, failures, defects per million opportunities (DPMO), defective parts per million (DPPM), the yield of each day and the test times. |
| **Pareto** | The parts, steps or measurements that fail most. |
| **Ppk** | Process performance (Ppk) of each measurement with limits: how well the values fit in them, with their mean and spread. |
| **Retest** | How many units needed more than one attempt, by day. |
| **Time loss** | Time spent on failed and errored runs, by day. |
| **Assets** | How long each instrument was connected, to see which are in use. |

[Metrics](../analysis/metrics.md) explains how each number is worked out.

## Actions

- **Group by** on the Pareto tab switches between part, step and measurement.
- **Refresh** reads the data again. The screen also updates when a run ends.

## Filters

**Phase**, **Part**, **Station**, **Profile**, **Lot**, **Since** and **Until** apply to every tab except **Assets**, which uses only the dates. The screen opens with the last 30 days.

**Development runs are left out when the data has runs of another phase.** A note, **development hidden**, says so, and a click on it includes them. If all runs are development, they are shown.

**No screen marks a run with simulated instruments.** They are always `development` runs, so they count here whenever development runs are shown. To leave them out, choose another **Phase**. See [Simulated runs](results.md#simulated-runs).

The address keeps the filters and the tab.

## Empty state

"No runs in the selected window. Widen the date range." on the Yield tab. The other tabs say what they need, such as measurements with limits for **Ppk**.

## Related pages

- [Check line health](../analysis/check-line-health.md): read these tabs in order.
- [Measurements](measurements.md): the values behind a Ppk.
- [Command line](../reference/cli.md): `testerkit metrics` prints the same numbers.
