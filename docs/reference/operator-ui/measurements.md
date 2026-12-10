# Measurements

**URL:** `/explore`

Draws one measurement across every finished run, one cell per set of test conditions. A cell shows how that measurement behaved at one combination of input values: its spread, its mean, its failures and its limits. Agents read the same cells through the `testerkit_input_set_cells` [MCP tool](../../how-to/overview/mcp-integration.md#reading-a-measurement-by-test-condition). The [operator UI tour](../../how-to/overview/operator-ui-tour.md) introduces this page.

The [Results detail Measurements tab](results/detail.md#measurements) is scoped to one run. This page spans every run in the window and answers questions like "does `v_out` still pass at `vin = 5 V` on bench-3 this month?", "which input combination is closest to its limit?" and "did this measurement drift over the last three weeks?"

When no measurements have been recorded yet, the page shows a quick-start card with a minimal [`verify`](../pytest/fixtures.md#verify--function) call that will populate it. Other empty states are listed under [Empty states](#empty-states).

## Vocabulary

- **Input set**: the input values a measurement was recorded at, such as `vin=5 V, load=1 A`, taken from the vector it ran in (see [vector expansion](../../how-to/execution/vector-expansion.md)). A measurement with no sweep has one input set.
- **Cell**: the readings of one input set (and, if you choose, one group such as a station) over the window, with the same limit set. A cell is never merged with another input set.
- **Limit set**: `limit_low`, `limit_high` and the comparator a reading was checked against. A cell never spans two limit sets; a limit change inside the window gives two cells.
- **Station day**: the calendar date at the station that ran the reading, not the UTC date. See [Station days](#station-days).
- **Window**: the span of [station days](#station-days) set by Since / Until. A reading's day is the station day its run started on. Since defaults to 90 days back.
- **Preset**: one of four ways to draw the cells, listed under [Presets](#presets).
- **Margin**: how far a cell's readings sit inside their limits; defined under [Table](#table).

## What the page opens on

The page opens on one measurement (the first by name, or the one in the URL), over the last 90 days, with the preset the data suggests:

- **Conditions** when an input varies in the data in view.
- **Trend** when no input varies, including when only one input set exists.

The chart draws cells first and the worst-first table sits under it. Individual readings are one click away.

## Filters

The filters sit above the chart and the table.

| Control | What it does |
|---|---|
| Measurement | The measurement to draw. Identified by step, name, characteristic ID (the `characteristic=` argument of [`verify`](../pytest/fixtures.md#verify--function), see [`testerkit_characteristics`](../pytest/markers.md#testerkit_characteristics)) and pin (the UUT pin the reading was taken on), so `v_out` on two pins is two entries (`v_out · OUT1`, `v_out · OUT2`). Offers only the measurements the chosen Part and Station recorded. When the page opens from a URL whose Part and Station recorded none, it offers every measurement; changing Part or Station on the page to a pair with none leaves the picker empty. Changing the measurement clears the Conditions values, X and Panels by. A Part or Station change that removes the current measurement from the picker does the same. |
| Part | Reads only that part number. |
| Station | Reads only that station hostname. |
| Phase | Reads only these [test phases](../cli.md#test-phase). `all` includes every phase. With none picked, the development rule below applies. The page remembers your choice in this browser; a phase in the URL takes precedence over the remembered one. |
| Since / Until | The window, in [station days](#station-days): the page compares the dates you pick to each station's local dates as they are, without converting them to your own time zone. Since defaults to 90 days back from today's UTC date, so near UTC midnight the default can be a day off from your date or the station's. The page leaves Since out of the URL while it is the default, so a bookmark's window moves forward with time. Until is inclusive; blank Until has no upper bound. One window applies to every preset. Typing: the field accepts `YYYY-MM-DD` and `YYYY/MM/DD`; text that is not yet a whole, real date is ignored and the last accepted value stays. Clearing Since brings back the 90-day default. Until before Since is not checked: the window holds no runs and the page shows "No readings of `<measurement>` in this window" with the dates it used. |
| Outcome | Keeps only readings with these [measurement outcomes](../../concepts/execution/outcomes.md#measurement-level): `passed`, `failed`, `skipped`, `errored`, `terminated`, `aborted`, `done`. Applies to the chart, the table, every trend and the drill-down. |
| Include retried attempts | Adds readings from vector attempts that a later retry superseded. Retries come from [`@pytest.mark.testerkit_retry`](../pytest/markers.md#testerkit_retry). Off by default, so each vector counts once, as its final attempt. |
| Conditions | One picker per input that varies. Choosing values keeps only the input sets with those values; the values of one input are alternatives. |

Single units and runs are not filters. Open a cell and read its raw values to find one unit or run.

Input values are compared exactly: `1000000` and `1000001` are two values, and an integer `5` is not the float `5.0`, so a sweep that recorded `vin=5` and one that recorded `vin=5.0` show as two conditions. The Conditions pickers and cell labels show a short form (`1e+06`); when two short forms would read the same, the picker shows the exact value instead.

### Station days

Every day on this page is a station day: the calendar date at the station that ran the reading. Each run records its station's offset from UTC when it starts (and, when it can, the station's time zone name), and the run's day is the date of its start time shifted by that offset. A run that crosses local midnight stays on the day it started. A run recorded before TesterKit captured the offset, or one with no offset, counts on its UTC date. [Station time](../../concepts/data/sessions.md#station-time) explains where the offset comes from.

A station's zone comes from the machine's own setting, or from the `timezone:` key in its station file when the machine's clock is not on site time (a container or CI machine on UTC). See [Setting the station's time zone](../../how-to/configuration/configuring-stations.md#setting-the-stations-time-zone). A change to either affects runs started afterwards only; the page does not correct runs already recorded.

To check what a run recorded, read its `station_utc_offset_minutes` and `station_timezone` fields ([parquet schema](../data/parquet-schema.md)), or read the axis label below after running one test.

**Runs in view.** The axis label below is worked out from the runs whose station day is inside the Since / Until window and that match Part and Station. It ignores the selected measurement, Phase, Outcome and Include retried attempts. A run the chart hides, or one that never recorded this measurement, can still change the label, including adding `; older runs in UTC`. Runs without an offset that fall before Since add no suffix; widen Since to include them and it appears.

The day axis of the [Trend preset](#presets) says how the runs in view cut their days. Each row below applies to the runs that have an offset:

| Axis label | When |
|---|---|
| `Day (station time, America/Los_Angeles)` | Exactly one zone name, and every run with an offset carries it. |
| `Day (station time, UTC−07:00)` | Not that case, at most one zone name, and one offset across all runs. |
| `Day (station time)` | At most one zone name, several offsets, and at least one station has more than one (a daylight-saving change). |
| `Day (each station's local time)` | More than one zone name; or no single usable zone name and each station has exactly one offset, with offsets differing between stations. |
| `UTC day` | None of the runs in view recorded an offset. |

When some runs in view have no offset, they sit on their UTC date and the label ends with `; older runs in UTC` inside the parentheses, for example `Day (station time, America/Los_Angeles; older runs in UTC)`. The page adds this suffix to any of the station-time labels above.

When stations in different zones share a chart without a group, one day combines each station's readings from its own local date, so one day can cover more than 24 hours of real time. The label `Day (each station's local time)` marks this case. [Group by](#drawing-controls) Station keeps the stations apart.

### Development hidden

TesterKit stamps a run `development` when no phase is set, the git tree is dirty, or instruments are mocked; see [test phase](../cli.md#test-phase) and [profiles](../../how-to/execution/profiles.md).

The page hides `development` runs only when the selected measurement's own readings, under the Part, Station, window and Include retried attempts filters, include another phase. A run with no phase counts as another phase: it stays on the chart and it hides development. The chip **development hidden** then appears beside the filters; click it to include development runs (it sets Phase to `all`). The page remembers that choice in this browser, so development runs stay visible on later visits. To return to the default rule, clear Phase. When development is the only phase the measurement has in view, the page shows it and says so: "Showing development runs. None are production or validation yet." Another measurement's phases do not decide this. The rule does not apply once you pick a phase or `all`.

## Presets

Four presets read the same window. A preset that does not apply is dimmed, and hovering it says why.

| Preset | Draws | Dimmed when |
|---|---|---|
| Conditions | One cell per input set. X is an input's value (numbers on a number axis, other values as categories); the other inputs become coloured series. | No input varies (one input set, or several that do not differ in any shared input). |
| Multi-vari | Conditions with a panel per value of a second input (see Panels by below) and series by the remaining inputs. Needs at least one condition value chosen. | Fewer than three inputs vary. |
| Trend | The selected input sets over [station days](#station-days), one cell per day, coloured pass or fail (Group by Outcome, see below) unless you choose another group. Needs at least one condition value chosen when several input sets differ, and at most 10 input sets selected. | No input sets in the window. |
| Stations | Conditions with the series split by station. | Only one station recorded the measurement in the window. |

If the URL asks for a dimmed preset, the page falls back to the default. The prompts that ask you to narrow the selection are described under [Narrow by](#narrow-by).

### Drawing controls

| Control | What it does |
|---|---|
| X | Which varying input sits on X. Defaults to the first varying input by name. Hidden on Trend and when no input varies. |
| Panels by | One panel per value of the chosen input. Defaults to the first varying input other than X on Multi-vari. Every panel shares one Y range. Needs a condition value chosen first. Hidden on Trend. |
| Group by | Splits and colours cells by Station, Part, Outcome or Phase. Without a group, readings from every station, part, outcome and phase are combined into one cell. Hidden on Stations, which always groups by station. On Trend there is no "none": the group is Outcome unless you choose another. |
| Connect | Offered only when X is numeric. Off by default. **Envelope band** joins each X value's min-max and mean ± standard deviation across X; **Line through means** joins the means. |

Cells are never joined by lines otherwise.

Every cell is drawn at its own input value. Cells that share an X value in one panel are spread a few pixels apart so they do not hide each other. The spread grows with the number of cells sharing that X, stops at 24 pixels either side, and shrinks further when the panel's X values lie close together (it stays within 40% of the smallest gap between them). With Connect on there is no spread, so the line passes through the drawn cells.

## Reading a cell

Each cell shows:

- a vertical bar from the smallest to the largest value,
- a box from mean − one standard deviation to mean + one standard deviation,
- a tick at the mean,
- a dot when the smallest and largest value are equal,
- `✕3` above it when three of its readings failed,
- dashes beside it at its limits.

The chart always draws the limits, and the Y range holds them. Hover a cell for its counts, mean, spread, limits and margin (defined under [Table](#table)).

Readings with no value, or a NaN or infinite value, draw nothing and count in no `n`; the cell still counts their failures. When no selected input set has any value to draw, the page shows "Nothing to draw for these selections".

## Narrow by

A calendar trend draws one trend per input set, so it needs at least one condition value chosen. Without one, and with several input sets that differ in some input, the chart area shows **Select a condition value to see trends** and lists the values of each varying input you have not yet chosen a value for, with how many input sets choosing that value would leave. Click a value to choose it. Three similar prompts list the same choices:

- **Narrow the selection to see trends**: more than 10 input sets are selected for a trend.
- **Too many cells to draw**: more than 5,000 cells match. This applies to every preset except Trend (Conditions, Multi-vari and Stations). It suggests narrowing by an input, part, station or window.
- **Select a condition value to facet by** followed by the input's name: Panels by (or Multi-vari) has no condition value chosen.

 When the chosen values match no input set at all, the chart area says **No input set has those values** and names them.

## Table

Under the chart, every cell in view, worst first: most failures, then smallest margin. Click a header to sort (every column except Limits); number columns sort as numbers. Tick rows to overlay the selected cells on one calendar trend under the table, one colour per cell, so you can compare their drift. The overlay draws at most 8 cells, one per palette colour; when you tick more, it draws the first 8 and says so.

| Column | Meaning |
|---|---|
| Input set | The input values of the cell. |
| Group | The Group by value, if any. |
| n | Readings that hold a numeric value. |
| Mean, Std, Min, Max | Statistics of those readings. Std is the sample standard deviation. |
| Failed | Readings whose outcome is `failed`. |
| Margin | The smaller of (smallest value − low limit) and (high limit − largest value), in the measurement's unit (named in the column header). Negative when a value lies outside a limit. Blank without limits. |
| Limits | Low and high limit of the cell. |

Margin uses each cell's own limits.

## Drill down

Click a cell on the chart, or a row in the table, to open it:

1. **Its trend by day.** The cell's days against its limits.
2. **A day's raw values.** Click a day on the trend, or **All days** for the whole window. A box plot with exact median and quartiles is drawn from these values; box plots appear only here. The day is a station day, but the **Run started** column shows each start time in your browser's time zone, so a time can fall on a different date than the day you clicked. The table lists each reading: run start, UUT serial, value, outcome, attempt (`final` or `retried`) and vector. **Include input / output values** adds the vector's chosen inputs or outputs as columns. When a chosen field holds values of several types, the area shows "Those fields cannot be included together" with the reason, and a warning notification; choose different fields.
3. **A run.** Click a raw row to open its run.

Choosing a day on a Trend preset cell works the same way. The drill-down shows exactly the rows of the cell you opened, including a cell whose group has no value (a run with no part number, for example, shows only those runs). It follows the Outcome filter and the development rule like the chart, and it groups the way the chart you opened it from is grouped.

## Live updates

The page re-reads when a run ends, and when you press **Refresh**. A run that is still in progress appears once it has finished. An open drill-down stays open across a re-read when its cell is still in view. Runs that finished before you opened the page do not trigger a re-read. The Measurement, Part, Station and Phase lists load when the page opens; reload the browser page to see a measurement first recorded after that.

## Bookmarkable URL state

The URL carries the measurement, filters, preset, drawing controls and chosen condition values. Defaults are left out, except the measurement, which is always written.

The URL does not carry the drill-down's **Include input / output values**, the ticked table rows, or the opened cell and day. A link without `phase` uses the recipient's remembered Phase, so the same link can show different data in two browsers. A `phase` that the page no longer offers is dropped, and a measurement that no longer exists falls back to the first measurement by name.

| Parameter | Meaning |
|---|---|
| `step`, `measurement`, `characteristic`, `pin` | The measurement. |
| `part`, `station` | Part number and station hostname. |
| `phase` | A test phase; repeat for several. `all` includes every phase. |
| `since`, `until` | The window, `YYYY-MM-DD`, in [station days](#station-days), not converted to a time zone. |
| `outcome` | A measurement outcome; repeat for several. |
| `retried` | `1` to include retried attempts. |
| `preset` | `conditions`, `multivari`, `trend` or `stations`. |
| `x`, `facet`, `group`, `connect` | X input, Panels by input, Group by (`station`, `part`, `outcome`, `phase`), Connect (`envelope`, `means`). |
| `where` | A chosen input value as `<input>=<value>`, with the exact value (`vin=5.0` for a float `5`, `vin=5` for an integer); repeat for several. |

## Empty states

| Title | Cause and next step |
|---|---|
| Measurements are unavailable | The query failed; "Check the data daemon, then reload." (see [`testerkit daemon status`](../cli.md#testerkit-daemon-status)) |
| The measurement could not be read | The read failed; "Try Refresh; if it persists, check the data daemon." (see [`testerkit daemon status`](../cli.md#testerkit-daemon-status)) |
| No readings of `<measurement>` in this window | "Widen Since, clear Part or Station, pick Phase 'all', or turn on Include retried attempts." |
| Nothing to draw for these selections | The selected input sets have no values to draw: rows are empty or NaN, or the Outcome filter removed them. Clear the Outcome filter or widen the window. |
| No cells match the selection | Table is empty. Clear a Conditions value or the Outcome filter. |
| No raw values for this selection | Drill-down has no rows. Pick another day, or clear the Outcome filter. |

## Common tasks

- **Find the combination closest to failing.** Open the measurement on Conditions and read the top rows of the table: failures first, then the smallest margin.
- **Watch one condition drift.** Choose a value of each varying input under Conditions, then open Trend.
- **Compare benches.** Open Stations, or Conditions with Group by Station.
- **See what went wrong in one cell.** Click it, choose the day, read the raw values, and click a row to open its run.
- **Include development runs.** Click the **development hidden** chip.

## See also

- [Operator UI tour](../../how-to/overview/operator-ui-tour.md) — how this page fits with the others
- [Concepts → Outcomes](../../concepts/execution/outcomes.md) — measurement outcome values
- [Results detail → Measurements tab](results/detail.md#measurements) — per-run measurement view
- [How-to → Setting the station's time zone](../../how-to/configuration/configuring-stations.md#setting-the-stations-time-zone) — the `timezone:` key that decides station days
- [Concepts → Station time](../../concepts/data/sessions.md#station-time) — what a run records and why station days are forward only
- [Metrics → Ppk](metrics.md#ppk) — process performance across the same data
- [Query API reference](../data/query-api.md) — the `MeasurementsQuery` calls (`input_set_cells` and related) this page reads
- [MCP integration → reading a measurement by test condition](../../how-to/overview/mcp-integration.md#reading-a-measurement-by-test-condition) — the same cells for an agent
