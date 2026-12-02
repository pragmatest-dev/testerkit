# Results — list view

**URL:** `/results`

Every TesterKit run lands in this table — finished and in-flight side by
side — sorted by start time, newest first. The view has two parts: a
stats strip above the table and the table itself.

Use it to find a specific run by serial, scan today's pass rate, drill
into a failing run, or watch a station's activity live.

## Stats row

![Results — stats row](../../../_assets/operator-ui/results/stats.png)

When the table has rows, a card strip above the table summarises the
current page's outcomes:

| Stat | Meaning |
|---|---|
| Total Runs | Total run count across this project's runs — not just the visible page. |
| Pass Rate (page) | Percentage of rows on the visible page with outcome `Passed`. |
| Passed | Rows on the visible page with outcome `Passed` (green chip). |
| Failed | Rows on the visible page with outcome `Failed` (red chip). |
| Errored | Rows on the visible page with outcome `Errored` (amber chip). |
| Latest | Start time of the newest run on the visible page (the table is always ordered newest-first). |

The rates and counts (except Total Runs) follow pagination — flip to
the next page and the numbers reflect that page's outcomes.

## Table

![Results — main table](../../../_assets/operator-ui/results/table.png)

Click a row to open the run's detail page at `/results/{run_id}`.

| Column | What it shows |
|---|---|
| Outcome | Colored chip — Passed, Failed, Errored, Skipped, Aborted, Terminated, Done, or Running for in-flight runs. A run with pending operator prompts also shows an amber bell with the prompt count; clicking the bell opens that run's live view (`/live/{run_id}`). The count updates every second. |
| Serial | UUT serial number stamped on the run |
| Part Number | UUT part number |
| Hostname | Station hostname that ran the test |
| Project | Project name from `testerkit.yaml` |
| Phase | Test phase facet (e.g. `development`, `production`, `characterization`) |
| Started | Run start timestamp, rendered in browser-local time |
| Steps | Total step count for the run |
| Meas | Total measurement count for the run |
| Ended | Run end timestamp, blank for in-flight runs |

The table body scrolls, the header stays pinned, and rows are always
ordered by start time, newest first. Cells with no value (e.g. a run
with no part number stamped) render blank.

The pagination footer at the bottom shows the current range
(`1-50 of N`) and a rows-per-page selector with options of 10, 25, 50,
and 100. The default is 50.

## Live updates

The table refreshes itself when runs start and end — no manual reload
needed. It shows runs from this project only; runs recorded by other
TesterKit projects don't appear here.

## Empty state

When the table has no rows, the stats strip is hidden and a single
card appears with a "Launch a Test" button that jumps to the Launch
Test view (`/launch`). Fresh installs always start in this state. The
card reads `No test results found.` / `Launch a test to populate this
list.`; when run files were refused it reads as described in
[Older-data notice](#older-data-notice).

## Older-data notice

Run files that the runs index refused are not listed. Two reasons:

- the file was written by an older TesterKit (its data format does not
  match the current one)
- the file could not be read

When any file was refused, the page shows the notice instead of
dropping them silently. With runs to list, an amber banner appears
above the stats strip, one line per reason:

```text
1 run in data was written by an older TesterKit (data format 0.1) and is not shown. They are still on disk. See the upgrade notes.
3 run files in data could not be read and are not shown. They are still on disk.
```

`data` is the data folder as a path relative to the project; a data
folder outside the project shows as the folder's own name. With
several files the first line reads `N runs in data were written by an
older TesterKit … and are not shown.` The `(data format …)` part is
omitted when the files carry no format stamp. The counts come from
`RunsQuery.refused_files()` in the
[Python query API](../../data/query-api.md).

When every file was refused and the table has no rows, the empty state
reads `No runs in the current data format.`, followed by the notice
lines and `Launch a test to write a run in the current format.`

`testerkit runs` prints the same lines after the table; with `--json`
they go to stderr so stdout stays valid JSON:

```cli
$ testerkit runs --limit 3
Run ID     Started                    UUT Serial      Project              Station              Outcome
----------------------------------------------------------------------------------------------------------
33f5ccda   2026-12-01T16:30:17-0700   UUT001          testerkit-dev                             passed
521efb1a   2026-12-01T16:15:55-0700   UUT001          testerkit-dev                             failed
200b1908   2026-12-01T16:15:52-0700   UUT001          audit-oc                                  failed
18 run files in data could not be read and are not shown. They are still on disk.
```

## Underlying data

The table reads from this project's runs index. Each row corresponds
to one TesterKit run — the same record you get from:

- `testerkit runs` on the command line
- `testerkit runs --json` for machine-readable output
- `RunsQuery` in the [Python query API](../../data/query-api.md)

For the full schema of one run row, see
[Models reference → `RunSummary`](../../data/models.md#model-runsummary).
For the event log these run rows are derived from, see
[Concepts → Event log](../../../concepts/data/event-log.md).

## Common tasks

- **Find a flaky test** — scan recent runs for a serial that appears
  with both `Passed` and `Errored` outcomes.
- **Compare two runs from the same UUT** — find the two runs for that
  serial and open their detail pages in adjacent tabs.
- **Watch live activity** — leave the view open during a test run;
  the table auto-refreshes on `run.started` / `run.ended` events.

## Bookmarkable URL state

This view does not currently encode filters or pagination in the URL —
the page always opens with the default sort (Started, newest first)
and the default 50-rows-per-page. Bookmarking the URL bookmarks the
landing state, not the current view.

## See also

- [`testerkit runs` CLI](../../cli.md#cli-runs) — the same data over the
  command line
- [Concepts → Outcomes](../../../concepts/execution/outcomes.md) — what each
  outcome value means and how rollups work
- [Results — detail](detail.md) — the per-run view you reach by clicking a row
