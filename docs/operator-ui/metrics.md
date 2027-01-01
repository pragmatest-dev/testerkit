# Metrics

The Metrics screen shows how a product or a line is doing over many runs. Open it at `/metrics`.

![The Pareto tab grouped by step, with bars for the failed and errored steps and a line for the cumulative percentage](../_assets/operator-ui/metrics.png)

## Contents

| Tab | Content |
|---|---|
| **Yield** | First pass yield, final yield, rolled throughput yield (RTY), runs, failures, defects per million opportunities (DPMO), units without an attempt (when there are any), a table of yield by sequence, the total yield of each day and the test times. |
| **Pareto** | The 15 parts, steps or measurements that fail most. |
| **Ppk** | Process performance (Ppk) of each step, set of conditions and measurement with limits: how well the values fit in them, with their mean and spread. **Readings of each unit** chooses the first, last or all readings of a unit. The 15 lowest are listed. |
| **Retest** | How many units were run more than once with the same sequence. |
| **Time loss** | Time spent on passed, failed and errored runs, by day. |
| **Assets** | How long each instrument was connected, to see which are in use. |

[Metrics](../analysis/metrics.md) explains how each number is worked out.

## Actions

- **Group by** on the Pareto tab switches between part, step and measurement.
- **Refresh** reads the open tab again. A run that ends updates it too.

## Filters

**Phase**, **Sequence**, **Part**, **Hostname**, **Station definition**, **Profile**, **Lot**, **Since** and **Until** apply to every tab except **Assets**, which uses only the dates, as days in the time zone of the computer that runs `testerkit serve`. Both days are included. The screen opens with the last 30 days.

**[Rehearsals](../profiles/rehearsals.md) are always left out. Development runs are left out when the data has runs of another phase.** A note, **development hidden**, says so, and a click on it includes them. If all runs are development, they are shown.

**The figures don't say which runs used [mocks](../stations/mocks.md),** objects that take the place of the instruments and return preset values. Such runs are always `development` runs, so they count here whenever development runs are shown. To leave them out, choose another **Phase**. See [Runs with mocks](results.md#runs-with-mocks).

**Sequence** is shown when the runs hold at least two choices; runs without a sequence are the choice `(no sequence)`. **Phase** offers `development`, the phases under `phases:` in `testerkit.yaml` and the phases found in the runs.

On the **Yield** tab, **Hostname**, **Station definition**, **Profile**, **Lot**, **Since** and **Until** choose [which first attempts count](../analysis/yield.md#first-attempt). The **Retest** tab does the same.

The address keeps the filters and the tab.

## Empty state

"No runs in the selected window. Widen the date range." on the Yield tab. The other tabs say what they need, such as measurements with limits for **Ppk**.

## Related pages

- [Check line health](../analysis/check-line-health.md): read these tabs in order.
- [Measurements](measurements.md): the values behind a Ppk.
- [Command line](../reference/cli.md): `testerkit metrics yield` and its other subcommands print the same numbers, except those of **Assets**.
