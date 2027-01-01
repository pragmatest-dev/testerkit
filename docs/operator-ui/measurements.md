# Measurements

The Measurements screen shows one measurement across runs and test conditions, so an engineer can see drift, spread and the distance to the limits. Open it at `/explore`.

![The measurement rail_3v3 at three input voltages, each with its spread, mean, limits and number of failures](../_assets/operator-ui/measurements.png)

## Contents

The chart draws one cell for each set of conditions, here the input voltages 3.3, 5 and 5.5 V. The line goes from the lowest to the highest value, the box is the mean plus and minus one standard deviation, and the dashes are the limits. A red number counts the failures. Here the highest value of each cell is above its upper limit.

The table below has the same cells, worst first. **Margin** is the distance to the nearest limit, and is negative when a value is outside.

## Actions

- The **Conditions** view puts an input on the X axis, **Trend** the days, and **Stations** compares benches. **Multi-vari** shows the spread over three inputs in one chart, and needs three that vary. A button that doesn't apply is dimmed, and its tooltip says why.
- **X** picks the input on the X axis. **Panels by** draws a chart for each value of another input. **Group by** splits the cells by hostname and station definition, part, outcome or phase. **Connect** joins the cells with a line through the means or a band.
- A click on a cell or row opens its trend. A click on a day, or **All days**, lists the single values, and a click on one opens its run.
- Tick several rows to compare their trends.
- The arrow at the top right of the chart saves it as a picture. Reloading **Conditions** with the same data and settings keeps the legend and colours in the same order as in the saved picture.

## Filters

**Measurement**, **Part**, **Hostname**, **Station definition**, **Phase**, **Since**, **Until**, **Outcome**, **Include retried attempts**, which adds the values of attempts that were repeated, and a list for each input under the **Conditions** filters. **Phase** offers `development`, the phases under `phases:` in `testerkit.yaml` and the phases found in the runs. The screen opens with the last 90 days. [Development runs](../profiles/phases.md#results-by-phase) are left out when other phases exist.

The address keeps the measurement, the filters and the drawing.

## Empty state

"No measurements recorded yet.", with a small test to copy. If only the filters exclude everything, it names the measurement and the dates.

## Related pages

- [Explore measurements](../analysis/explore-measurements.md): answer a question with this screen.
- [Comparable results](../analysis/comparable-results.md): which values belong in one cell.
