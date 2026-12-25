# Results — single run detail

**URL:** `/results/{run_id}`

The detail view is what you land on after clicking a row in the
[Results list](list.md). It shows everything TesterKit recorded for one
run: a sticky summary header, an Overview with stats, and tabs for
Steps, Measurements, Files, Channels, Events, the Execution Timeline
(multi-site runs only), and UUT History.

You can also leave it open during a run to watch progress live — the
status chip shows a "Live" indicator and the tables fill in as steps
and measurements arrive. See [Live updates](#live-updates) below.

If the run ID in the URL doesn't resolve, the page shows a
"Run not found." card with a link back to the list.

## Summary header

![Detail — summary header](../../../_assets/operator-ui/results/detail-header.png)

The header sticks to the top of the viewport as you scroll the tab
content. It carries:

| Element | What it shows |
|---|---|
| Title | The static label `Test Run Summary` |
| Outcome chip | Colored chip showing the current status. For finished runs the chip reads the final outcome (`PASSED`, `FAILED`, `ERRORED`, `SKIPPED`, `TERMINATED`, `ABORTED`, or `DONE`). For in-flight runs the chip reads `RUNNING`, and an animated blue dot + `Live` label appears next to it. |
| Back button | Returns to the [Results list](list.md) (`/results`) |
| Part Number | UUT part number stamped on the run |
| Serial | UUT serial number |
| Hostname | Station hostname that ran the test |
| Project | Project name from `testerkit.yaml` |
| Started | Run start timestamp, rendered in browser-local time |
| Ended | Run end timestamp, `—` while the run is in-flight (replaced live when the `run.ended` event arrives) |

## Sites

A launch that tested several units at once shows a **Sites** filter
above the tabs: each site with its unit's serial and outcome. The page
opens on the run you clicked. Click a site to add or remove it, or
**All** to show every one. A launch with one site has no filter.

With several sites shown, every tab covers them together:

- The header counts their outcomes (`7 PASSED`, `1 FAILED`).
- Steps, Measurements and Events have a **Site** column, and the same
  step's rows of each site are next to each other.
- Files and captures of the same step are side by side, each named with
  its site.
- UUT History lists the other runs of every unit shown, with its serial.

The filter is there while the launch is still running, and adds a site
when its run starts.

## Tabs

Below the header, a tab strip switches between eight views. The
Execution Timeline tab only appears for multi-site runs (a session
that holds more than one run, one per site).

| Tab | What's there |
|---|---|
| Overview | Two stats cards summarising steps and measurements |
| Steps | The step table — one row per step execution, in execution order |
| Measurements | The measurement table — one row per recorded measurement |
| Files | Every file the run saved, as a grid of previews |
| Channels | The channels the run recorded, and the waveforms its steps captured |
| Events | The run's event log |
| Execution Timeline | (multi-site only) Gantt-style chart of all sites in the parallel session, with this run's site highlighted when it is the only one shown |
| UUT History | A short list of other runs for the same UUT serial |

The active tab is mirrored into the URL (`?tab=Steps`, `?tab=Measurements`,
etc.), so a bookmark lands the reader back on the same tab.

### Overview

![Detail — Overview tab](../../../_assets/operator-ui/results/detail-overview.png)

Two cards. Each is clickable — click anywhere on a card to jump to
the corresponding tab.

**Test Statistics:**

| Stat | Meaning |
|---|---|
| Steps | Total step count for the run |
| Passed | Steps whose outcome is *not* `Failed`. Note this counts `Errored`, `Skipped`, in-flight, waiting, and never-ran steps as passed too — it's a `total − failed` calculation, not "judged passed." |
| Failed | Steps whose outcome rolled up to `Failed` |
| Pass Rate | `Passed / Steps`, rendered as a percentage rounded down (e.g. `99.7%` shows as `99%`). Shown only when the run has at least one step. |

**Measurement Statistics:**

| Stat | Meaning |
|---|---|
| Measurements | Total measurement count for the run |
| Passed | Measurements with outcome `Passed` |
| Failed | Measurements with outcome `Failed` |
| Pass Rate | `Passed / Measurements`, rendered as a percentage rounded down. Shown only when the run has at least one measurement. |

### Steps

![Detail — Steps tab](../../../_assets/operator-ui/results/detail-steps.png)

One row per step execution, in execution order — including skipped
and never-run steps.

| Column | What it shows |
|---|---|
| # | Sequence-relative position within the parent step. Sweep variants of the same step share this number, distinguished by Vector. |
| Step | Sequence-qualified path (e.g. `TestPowerSequence/test_efficiency`). Falls back to the step name when no path is recorded. |
| Vector | Which sweep variant. `0` for non-swept steps; otherwise `0..N-1` across the variants of a step. |
| Outcome | Colored chip showing the step's outcome. Beyond the final-state vocabulary listed for the header chip, step rows can also show `RUNNING` (started, not ended), `WAITING` (planned, not started, run still open), and `NEVER RAN` (planned, never started, run ended). A planned step with a skip reason shows `SKIPPED`, with the reason in Message. |
| Message | The reason recorded with the row's outcome: a skip reason, an error text, a `fail("why")` text, or why a planned record never started (`not started: <run message>`, or `not started: the run ended before it started` when the run recorded no message; blank while the run is open). Blank when no reason was recorded; a failure judged by limits has none. |
| Duration (s) | Wall-clock duration in seconds, formatted to 3 decimals. `—` when the step hasn't finished. |
| Measurements | Number of measurements recorded inside this step |
| Inputs | Commanded sweep parameters for this step / vector, rendered as compact `key=value` pairs (bare parameter names, e.g. `freq=1000.0, level=-10.0`). Blank for non-swept steps. |
| Outputs | Recorded vector-level observations for this step / vector, in the same compact `key=value` form. Blank when none were stamped. |

#### Show filter

A **Show** dropdown sits above the steps table and filters the rows:

| Show | Rows listed |
|---|---|
| All | Every record (default) |
| Ran | Records that started |
| Didn't run | Records that never started: steps not started, skipped steps, and sweep vectors that were planned but not run |

The value is mirrored into the URL as `?show=all|ran|not_run`. A missing
or unknown value is treated as `all`. Changing **Show** collapses any
expanded summary row. See [Bookmarkable URL state](#bookmarkable-url-state).

#### Unrun vectors summary row

Two or more consecutive unrun vector rows of one step collapse into one
summary row:

```text
rail   1–5   5 points not started: vin 4.3…8.3
```

The Vector column shows the first and last vector index. The Message
column shows the count, then each sweep input's range (`min…max` for
numeric values) or its distinct values. Click the summary row to
expand it into its vectors; click again to collapse. A single unrun
vector is not collapsed and shows its own message.

#### Empty state

With **Show** set to All, an empty table reads `No steps recorded yet.`
With **Show** set to Ran or Didn't run, it reads
`No steps match Show: Ran. Set Show to All to see every step and vector.`
(or `Show: Didn't run`).

### Measurements

![Detail — Measurements tab](../../../_assets/operator-ui/results/detail-measurements.png)

One row per recorded measurement. Use this view when you care about
the values themselves, not the step structure around them.

| Column | What it shows |
|---|---|
| Step | The step name this measurement belongs to |
| Measurement | The measurement name passed to `verify` or `measure` |
| Value | Measured value with units appended (e.g. `3.31 V`). `—` when the measurement recorded no value (errored). |
| Limits | The low–high band the value was checked against (e.g. `3.135 – 3.465`). `—` when no limit was active. |
| Outcome | Colored chip showing the measurement outcome |
| Saved | What the same step saved under the same conditions. Click to open the Files or Channels tab, narrowed to it |

Empty measurements render the `No measurements recorded yet.` message
until the first row arrives.

### Files

Every file the run saved (pictures, logs, data files, x/y captures),
whether or not the step that saved it measured anything. It is a grid
with one card per file, under the step that saved it; the vectors of a
swept step are listed apart, with their inputs. **Files from** narrows
the grid to one step. During a run, a step's files appear when the step
ends. A run that saved nothing says so.

A card shows what is inside (the curve, the image, the first lines of a
log) with the file's name, type and size, and is read when you scroll to
it. Click a card to open the file, or to download a type the page cannot
show. A waveform or an x/y capture (an IV curve, a spectrum) opens as a
plot with its units; above the `channels.display_max_points` limit the
plot is reduced the way a [channel's chart](../channels/detail.md#chart)
is.

### Channels

The channels the run's session wrote, with the latest value and a small
curve each; click one to open its [channel page](../channels/detail.md).
A run of a multi-site launch leaves out the other sites' channels.

Below the table are the captures its steps recorded with `observe`, such
as a waveform, one card each under the step that recorded it. **Captures
from** narrows them to one step. A capture opens as a plot, with a link
to download the channel's data.

### Events

The run's event log, oldest first, with the session's own events (its
start, instruments and channels). Click a row to see the whole event. The
tab reads the session's newest 10,000 events; the
[Events](../events.md) screen filters by type, role and time.

### Execution Timeline (multi-site only)

The Execution Timeline tab only appears for multi-site parallel
sessions — a session that holds more than one run, one per site.
It loads on demand: the first time you click the tab, the chart
fetches the session's full step list and draws a Gantt of every
site's activity, with this run's site highlighted.

For single-site runs (the common case) the tab is hidden entirely.

### UUT History

A short table of other runs for the same UUT serial — useful for
"is this unit's last 5 runs all green?" checks. For an ended run it
loads right after the page renders; for an in-flight run, on first
click. Up to 10 rows, drawn from the project's most recent
100 runs — older history for the same UUT isn't shown here. Click
any row to jump to that run's detail page.

When no other runs exist for the UUT serial within that window, the
tab body shows `No other runs found for UUT: <serial>`.

## Live updates

When you open the page on an in-flight run, four event types feed
live updates:

- `run.ended` — flips the status chip from `RUNNING` to the final
  outcome, fills in the `Ended` timestamp, and stops the Live indicator
- `test.step_started` and `test.step_ended` — refresh the Steps table
  and the Overview stats
- `test.measurement` — refreshes the Measurements table and the
  Overview stats

Once the run ends, the page stops watching for updates and keeps the
final values. If live updates aren't available when the page loads,
the page stays static — refresh manually to see new rows.

## Underlying data

The detail view shows the run header/status, its steps, and its
measurements — the same run data as the [Results list](list.md), with
the step and measurement detail. The same data is available from the
CLI and Python:

- [`testerkit show {run_id}`](../../cli.md#testerkit-show) — pretty-printed
  overview; `-f json` for machine-readable, `-f html`/`pdf` for a
  rendered report
- [`testerkit export {run_id} -f csv|json|stdf|hdf5|tdms|mdf4`](../../cli.md#testerkit-export)
  — dump the run in a downstream-tool format

For the Python equivalents, see [`RunsQuery` and friends](../../data/query-api.md).

For the underlying schemas, see
[Models reference → `RunSummary`](../../data/models.md#runsummary),
[`TestStep`](../../data/models.md#teststep), and
[`Measurement`](../../data/models.md#measurement).

## Common tasks

- **Drill into a failing measurement** — open the Measurements tab,
  scan for `FAILED` chips, then jump to the UUT History tab to see
  whether the prior run for the same UUT had the same failure.
- **Pull a waveform or log** — on the Measurements tab, click what the
  measurement's **Saved** column lists, or open the Files or Channels
  tab and click the card.
- **Watch a long test live** — open the detail page during the run
  and leave it; the chip shows `RUNNING` with a Live dot, and tables
  fill in as steps and measurements arrive.

## Bookmarkable URL state

The active tab is mirrored into the URL via the `tab` query parameter,
and the Steps **Show** filter via the `show` query parameter:

| URL | View |
|---|---|
| `/results/{run_id}` | Overview (default) |
| `/results/{run_id}?tab=Steps` | Steps |
| `/results/{run_id}?tab=Steps&show=ran` | Steps, Show: Ran |
| `/results/{run_id}?tab=Steps&show=not_run` | Steps, Show: Didn't run |
| `/results/{run_id}?tab=Measurements` | Measurements |
| `/results/{run_id}?tab=Files` | Files |
| `/results/{run_id}?tab=Files&step=test_ripple` | Files, only those `test_ripple` saved |
| `/results/{run_id}?tab=Channels` | Channels |
| `/results/{run_id}?tab=Measurements&site=all` | Measurements of every site of the launch |
| `/results/{run_id}?site=left,right` | Overview of the sites named `left` and `right`; a site without a name is its index |
| `/results/{run_id}?tab=Events` | Events |
| `/results/{run_id}?tab=Execution%20Timeline` | Execution Timeline (multi-site only) |
| `/results/{run_id}?tab=UUT%20History` | UUT History |

`show` accepts `all`, `ran`, or `not_run`; `all` is omitted from the
URL. Bookmarking the URL bookmarks the run, the open tab, and the Show
value.

## See also

- [Results list](list.md) — the table you came from
- [`testerkit show` CLI](../../cli.md#testerkit-show) — the same data over the
  command line
- [Concepts → Outcomes](../../../concepts/execution/outcomes.md) — what each
  outcome value means and how rollups work
- [Concepts → Step hierarchy](../../../concepts/execution/step-hierarchy.md) —
  how classes, methods, and vectors nest in the Steps table
