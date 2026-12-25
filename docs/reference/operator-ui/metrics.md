# Metrics

**URL:** `/metrics`

The Metrics view answers fleet-level questions across all runs in
the index. Six tabs share one filter bar: Yield, Pareto, Ppk,
Retest, Time loss, Assets.

## Filter bar

![Metrics — filter bar](../../_assets/operator-ui/metrics/filters.png)

| Control | What it filters | Notes |
|---|---|---|
| Phase | The run's [test phase](../../how-to/execution/profiles.md): `development`, each phase found in the runs, or `all` | Multi-select. Pick phases to show only those; picking `all` with other phases means `all`. With none picked, the tabs other than Assets apply one rule, evaluated once over everything Part, Station, Lot, Since and Until leave in view, not once per part: if any measurement in view is from a phase other than `development` (`validation`, `characterization`, `production`, or no phase recorded), `development` runs are left out of every part. A part that has only development runs then disappears while another part in view has other-phase data; narrow Part to that part (or Lot to a lot that holds only development runs) and its development runs show, under the note "Showing development runs. None are production or validation yet." (shown when development is all that is in view). While development is left out, a **development hidden** chip appears beside the filters. Click it to include development: Phase becomes `all`. To return to the default rule, clear Phase. TesterKit stamps a run `development` when no phase is set, the git tree is dirty, or instruments are mocked; see [test phase](../cli.md#test-phase). |
| Sequence | The [sequence](../../concepts/execution/sequences.md) the run ran | Multi-select. Shown when the runs hold at least two choices. Runs without a sequence (plain `pytest`) are the choice `(no sequence)`. |
| Part | UUT part number | Multi-select. Populated from runs in the index. |
| Station | Station hostname | Multi-select. Populated from runs in the index. |
| Lot (optional) | Lot number (the run's `uut_lot_number`) | Free-text, matched exactly: case-sensitive, no wildcards. Leave blank for all. The lot number comes from the run's `--uut-lot-number` option (see [command-line flags](../overview/pytest-native.md#command-line-flags)). Narrows every tab except Assets, and the Phase rule above counts only the runs of that lot. Changes re-fetch after a short pause in typing. |
| Profile | The [test profile](../../how-to/execution/profiles.md) the run used (`profile_id`) | Multi-select. Populated from runs in the index. Narrows every tab except Assets. In `development`, the profile is what tells runs apart. The Phase rule above does not count it: pick `all` under Phase if a profile's runs are all in `development` while other data in view is not. |
| Since (optional) | Earliest [station day](#station-days) a run started on, `YYYY-MM-DD` | Date picker, or type the date directly. The page fills in 30 days ago only when it opens without `since` in the URL; clearing the field afterwards removes the lower bound. Typed text that is not a whole, valid date (for example `2026-02-30`) is ignored: the last accepted date stays and nothing re-fetches. |
| Until (optional) | Latest [station day](#station-days) a run started on, `YYYY-MM-DD`, inclusive | Date picker, or type directly. Blank means no upper bound. Bad typed dates are ignored as for Since. |
| Refresh | Force a re-fetch of the active tab | Filter changes already re-fetch automatically; use Refresh only to pick up new runs that arrived while the page was open. |

Every filter applies to every tab, except that Assets uses only Since
and Until: instruments are keyed by role + resource rather than by run context.

Assets reads Since and Until differently from the other tabs; see [Assets](#assets). The
axis labels on the yield trend, Retest and Time loss are described under [Day labels](#day-labels).

### Station days

A station day is the calendar date at the station that ran the run, taken from the UTC offset
the run recorded when it started. Since, Until and every daily bucket on the tabs other than
Assets (the Yield trend, Retest and Time loss periods) are station days. The page compares the
dates you pick to those local dates as they are; it does not convert them to your own time
zone. A run that crosses local midnight counts on the day it started, and a run with no
recorded offset counts on its UTC date.

Retest and Time loss return one row per part, station, phase and day. The page does not
add stations together: with several parts, stations or phases in view, the same day appears
once for each. The yield trend adds them together and draws one line per sequence. The same rule draws the days on the
[Measurements page](measurements.md#station-days).

A run gets its offset from the station's time zone when it starts: the machine's own setting,
or the `timezone:` key in the station file; see
[Setting the station's time zone](../../how-to/configuration/configuring-stations.md#setting-the-stations-time-zone)
and [Station time](../../concepts/data/sessions.md#station-time).

### Tab loading

The active tab fetches its data once and caches the result. Switching
to a tab you've already loaded reuses the cached result; changing any
filter clears all caches so every tab re-fetches on next visit.

## Tabs

The filter bar is shared. Each tab below shows a different lens on
the same filtered set of runs.

### Yield

#### How yield is counted

- A **unit** is a part number and a serial number. A run with no serial is a unit of its own.
- An **attempt** is a run that passed, failed or errored. An errored run is an attempt that did
  not pass. A run that was stopped, or in which nothing was judged, is not an attempt.
- A unit's **first attempt** is its first ever for that part, phase and sequence.
- **First-pass yield** is the units that passed on their first attempt. **Final yield** is the
  units that eventually passed: a later failed or errored run does not take a pass back.
- A unit that went through several sequences or phases counts as passed only if it passed in
  each of them.
- Station, Lot, Profile, Since and Until choose which first attempts are counted; they never
  turn a later attempt into a first one. A unit that failed on one station and passed on a
  second is not a first pass on the second. Its later attempts count wherever and whenever they
  ran. A unit whose first attempt is outside the filters is in neither first-pass nor final
  yield.
- **Total yield** (passed runs ÷ attempts) and **runs per unit** (attempts ÷ units) count the
  runs the filters leave. To judge one station on its own runs, use total yield.

With no first attempt in view, first-pass and final yield show `—`.

![Metrics — Yield tab](../../_assets/operator-ui/metrics/yield.png)

The default landing tab. Three blocks stacked vertically.

**Summary cards** (top row, 7 cards):

| Card | Meaning |
|---|---|
| First Pass Yield | Percentage of [units](#how-yield-is-counted) that passed on their first attempt |
| Final Yield | Percentage of units that eventually passed (on the first attempt or a later one) |
| RTY | Rolled throughput yield — the chance a unit clears every step with no rework. A step that failed or errored and never passed makes it 0 |
| Total Runs | Run count in the filtered window |
| Total Failures | Run count with outcome `Failed` only. Errored runs are tracked separately under [Time loss](#time-loss); they don't roll into this count. |
| DPMO | Defects per million opportunities |
| Units without an attempt | Units with runs in view but none that passed, failed or errored, for example every run was stopped |

A line under the cards says which units and runs the figures count.

**Yield by sequence** — shown when two or more sequences are in view, one row per sequence, with these columns:

| Column | Meaning |
|---|---|
| Sequence | The sequence, or `(no sequence)` for runs without one |
| Units first tested | Units whose first attempt is in view |
| First pass yield / Final yield | As on the cards, for this sequence |
| Runs | Attempts in view: runs that passed, failed or errored |
| Total yield | Passed runs ÷ runs |
| Runs per unit | Runs ÷ the units those runs tested |
| Units without an attempt | As on the card, for this sequence |

**Total yield over time** — one line per sequence: passed runs as a percentage of runs, by
station day, with the [day label](#day-labels) as its x-axis name.
The window's resolution is always daily; longer ranges show
more daily points, not a coarser bucket.

**Test Time Statistics** — 4 cards summarising per-run duration:
Average, Minimum, Maximum, P95.

### Pareto

![Metrics — Pareto tab](../../_assets/operator-ui/metrics/pareto.png)

Bar chart of failure counts grouped by one of three lenses
selectable via the **Group by** dropdown above the chart (URL
parameter: `pareto_group`):

| Group | Bars show |
|---|---|
| Part | Most-failing UUT part numbers |
| Step | Top failing steps, grouped by step path, across the filtered runs |
| Measurement | Top 15 measurements with the most failures. Limited to limit-bearing measurements. Bars are labelled `step_name: measurement_name` so the same measurement name under different steps shows as distinct bars. |

The leftmost bar is the biggest single contributor to lost yield.

### Ppk

![Metrics — Ppk tab](../../_assets/operator-ui/metrics/ppk.png)

Process Performance index per measurement — how much margin each
measurement has against its limits. Top 15 measurements ranked by
Ppk ascending (**worst Ppk first**, so the table opens on what
needs attention).

| Column | What it shows |
|---|---|
| Measurement | Measurement name |
| Characteristic | The part characteristic the measurement maps to, when one is configured |
| Pin | The UUT pin, when configured |
| Ppk | Ppk value. Color-coded: green ≥ 1.33, orange ≥ 1.00, red < 1.00. `N/A` (grey) when Ppk can't be computed — typically zero variance across samples, or no limits configured on the measurement. |
| Mean | Sample mean |
| σ (sigma) | Sample standard deviation |
| n | Sample count |

A measurement that doesn't appear in this table either has no
limits configured or has fewer than 10 samples in the filtered
window (the minimum-sample threshold for the Ppk calculation).

### Retest

Bar chart + table of retest activity, one row per part, station, phase and daily period:

| Column | What it shows |
|---|---|
| Period | Station day; the column header and chart axis show the [day label](#day-labels) |
| Serials | Distinct UUT serials tested in the day, for that part, station and phase |
| Retested | UUT serials that ran more than once |
| Rate | `Retested / Serials` as a percentage |
| Avg retries | Mean number of retries (executions − 1) across the UUTs in that row. A row where every UUT ran once shows `0.00`; a row where some UUTs ran twice or more shows a fractional value. |

When no rows exist, the tab shows a message about how retest data is
populated.

### Time loss

Stacked-bar chart + table of wall-clock time spent, one row per part,
station, phase and daily period, split by outcome:

| Column | What it shows |
|---|---|
| Period | Station day; the column header and chart axis show the [day label](#day-labels) |
| Total (s) | Total wall-clock test time in that row's day |
| Pass (s) | Time spent on passing runs |
| Fail (s) | Time spent on failed runs |
| Error (s) | Time spent on errored runs |

The chart's stacked bars use green / red / amber for pass / fail /
error.

### Assets

Per-instrument utilization across the selected date window. Phase /
Part / Station / Lot filters don't apply here — instruments are keyed
by role + resource, not by run context. On this tab Since and Until are UTC
dates, not station days; the card caption and the empty-state text say so.

| Column | What it shows |
|---|---|
| Role | Instrument role (e.g. `dmm`, `psu`) |
| Resource | VISA / SCPI / serial resource string |
| Sessions | Distinct session IDs that connected the instrument |
| Connected (s) | Total seconds the instrument was connected |
| Share | Percentage of total instrument-connected time |

Only Since bounds the events the tab reads: connect and disconnect
events before 00:00 UTC of the Since date are left out. Until does not
drop later events. It is only the end time for a connection with no
later disconnect, taken as 00:00 UTC of the Until date; connect and
disconnect events after that date still count. A blank `Since` means no
lower bound, so TesterKit uses every event it has. A blank `Until` means
an open connection runs to the current time.

When the window is empty (no instrument connect/disconnect events
recorded), the tab shows a message about how the data is populated.

## Day labels

The Yield trend's x-axis, and the Period column and x-axis of Retest and Time loss, carry the
same day label the Measurements page puts on its day axis, for example `Day (station time,
America/Los_Angeles)` or `UTC day`; [Station days](measurements.md#station-days) lists every
form, including `; older runs in UTC`. The page works the label out from the runs in the Since /
Until window that match Part and Station, with the same rule as the Measurements page. With
several parts or stations picked, it covers exactly those. For the label, Part and Station
are matched exactly, with no wildcards. Assets has no day label: it reads Since and Until as UTC dates.

## Bookmarkable URL state

Every filter and the active tab are written to the URL as query
parameters, so a URL captures the view it names. Two defaults are not written to the URL: the 30-day Since fills in on load but enters the URL only after you change a filter or switch tabs, and an unset Phase applies the rule above to the recipient's data (set Phase and Since before you copy the link if the view must match exactly):

| Parameter | Meaning |
|---|---|
| `phase` | Repeat for each selected phase: `?phase=production&phase=validation`. `phase=all` includes every phase, development too. A link without `phase` applies the Phase rule to the recipient's data, so two people can see different runs. |
| `sequence` | Repeat per selected sequence |
| `part` | Repeat per selected part |
| `station` | Repeat per selected station |
| `lot` | Lot number, one value (matched exactly) |
| `since`, `until` | Date range, `YYYY-MM-DD` |
| `tab` | `Yield` (default), `Pareto`, `Ppk`, `Retest`, `Time loss`, or `Assets` |
| `pareto_group` | `part`, `step`, or `measurement` (only meaningful on the Pareto tab) |

Sharing a Ppk URL with the Pareto group set has no effect — irrelevant
parameters are ignored by tabs that don't use them.

## Underlying data

The page reads from the same runs / measurements index as the
[Results list](results/list.md), with per-tab aggregation queries
running on demand when the tab loads. When a run finishes, the page
picks up the new data automatically (it watches for `run.ended`) —
no Refresh needed.

CLI equivalents per tab, all accepting the flags `--test-phase`, `--uut-part-number`,
`--station-hostname`, `--uut-lot-number`, `--profile-id`, `--sequence-id`, `--since`, `--until` and `--json` for
machine-readable output. The flags differ from the page's filters:
`--since` and `--until` take a local datetime (UTC with `--utc`) or a
duration such as `7d`, not station days; `--test-phase`, `--uut-part-number` and
`--station-hostname` and `--sequence-id` take one value each.

| Tab | CLI |
|---|---|
| Yield (cards + Test Time Statistics) | [`testerkit metrics summary`](../cli.md#testerkit-metrics-summary) |
| Total yield over time chart | [`testerkit metrics trend`](../cli.md#testerkit-metrics-trend) |
| Pareto | [`testerkit metrics pareto`](../cli.md#testerkit-metrics-pareto) |
| Ppk | [`testerkit metrics ppk`](../cli.md#testerkit-metrics-ppk) |
| Retest | [`testerkit metrics retest`](../cli.md#testerkit-metrics-retest) |
| Time loss | [`testerkit metrics time-loss`](../cli.md#testerkit-metrics-time-loss) |
| Assets | (no CLI equivalent yet) |

The same queries are available as Python classes in the analysis
module — useful for embedding metrics into a notebook or a custom
report.

## Common tasks

- **Find the dominant failure mode** — Pareto tab, set Group by to
  `Step`, then `Measurement`. The leftmost bar is the biggest single
  source of failures.
- **Spot a measurement riding the limit** — Ppk tab, scan for orange
  or red chips (Ppk < 1.33). Note the measurement name, then open
  the [Results list](results/list.md), drill into a recent run, and
  search the Measurements tab for that name to see the actual values.
  (The Ppk table itself doesn't link out.)
- **Justify a new station** — Time loss tab, sum the fail + error
  columns over the last month. Compare with the cost of operator
  rework.
- **Share an investigation snapshot** — set the filters, copy the
  URL, paste it into a chat or ticket. Pick Phase explicitly and set
  Since (or change any filter) before you copy, so the link carries
  both; otherwise the recipient's Phase rule and 30-day window apply
  to their own data.

## See also

- [Results list](results/list.md) — the run-level table this rolls up from
- [Measurements page](measurements.md) — station days and day labels on the measurement axis
- [Setting the station's time zone](../../how-to/configuration/configuring-stations.md#setting-the-stations-time-zone) — the `timezone:` key that decides station days
- [Concepts → Station time](../../concepts/data/sessions.md#station-time) — what a run records
- [`testerkit metrics` CLI group](../cli.md#testerkit-metrics-group) — per-subcommand
  links are in [Underlying data](#underlying-data) above
- [Concepts → Outcomes](../../concepts/execution/outcomes.md) — how
  pass / fail / error are decided in the first place
