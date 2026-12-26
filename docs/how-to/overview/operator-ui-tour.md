# Tour of the Operator UI

A map of the sidebar entries behind `testerkit serve`, grouped by
the same section bands the sidebar uses. Use this as a "what does each
sidebar entry do" lookup; the per-screen [reference pages](../../reference/operator-ui/)
have the field-by-field detail.

The operator UI starts when you run `testerkit serve` from a project
root — by default it listens on `http://localhost:8000`. Open that
URL in a browser; everything below is a click in the left sidebar.

The sidebar marks the section of the page you are on, including the pages below it. An
editor page also names the kind of file it shows, beside the file dropdown (inside it on
a phone).

## Stopping `testerkit serve`

Stopping `serve` stops the runs it started and waits for their cleanup. Ctrl-C, SIGTERM and a closed terminal do the same: new launches are refused, each run is asked to stop, the website stays up until the last cleanup has ended, so you can still answer a question it asks, and then `serve` ends. There is no time limit. Pressing Ctrl-C again prints which runs it waits for and skips nothing. `Ctrl-\` ends the runs now, without the rest of their cleanup, so outputs can stay on.

Closing a browser tab changes nothing: `serve` started the run, not the tab. If `serve` is killed (`kill -9`), its runs notice, run their cleanup and end on their own.

With `--reload`, an edit to TesterKit's own source restarts the server, which stops its runs and waits for them first.

## Running it as a service

A service manager limits how long a stopping service may take, and kills what is left. With systemd the default is 90 seconds, which can cut a cleanup off and leave an output on. Set no limit, and signal only `serve` first, so that the data services keep running during cleanup:

```ini
[Service]
WorkingDirectory=/path/to/your/project
ExecStart=/path/to/venv/bin/testerkit serve
TimeoutStopSec=infinity
KillMode=mixed
```

A computer that shuts down can still cut a cleanup off. This is Linux; on macOS (`ExitTimeOut` in launchd) and with Windows service wrappers it is untested.

## ACTIVE TESTS (dynamic)

Above the static sidebar groups, an **ACTIVE TESTS** block appears
whenever a run is in progress. Each row is a link to that run's
live view at `/live/<launch_id>`. If a test is paused waiting for an
operator dialog, the row is amber with a "N dialog(s) waiting"
hint — that's the signal to click in and respond. When no runs are
active, the block is hidden.

## NAVIGATION

The day-to-day workflow lives here: see a run, start a run, browse
results, inspect metrics, plot measurements.

### Dashboard — `/`

The landing page. Shows every station on the bench as a clickable
card (clicking opens `/launch?station=<id>` pre-filled to that
station) above a "Recent Runs" table of the last few runs across
the project. No part-based filtering happens here — every
station card is shown unconditionally.

→ [Dashboard reference](../../reference/operator-ui/dashboard.md)

### Launch Test — `/launch`

A single-form view for starting a test from the browser instead of
the CLI. Fields in order: Part, UUT Serial, Test Path, Station,
Mock Hardware, Operator. Click Start Test to redirect to the live
monitor at `/live/<launch_id>`. Pre-fill via `?part=&station=&mock=1`
URL parameters.

→ [Launch Test reference](../../reference/operator-ui/launch.md)

### Results — `/results`

The run-history table. One row per run with filters above:
date range, part, station, outcome. Click any row to drill into
the detail view at `/results/<run_id>` (overview card, step tree,
measurements table).

→ [Results list](../../reference/operator-ui/results/list.md) ·
[Results detail](../../reference/operator-ui/results/detail.md)

### Metrics — `/metrics`

Six analytical lenses on the run history (Yield, Pareto, Ppk,
Retest, Time loss, Assets). Filters above the tab strip — same
filter set as the Results list, applied to whichever lens is
active. Best entry point for "is the line healthy" questions.

→ [Metrics reference](../../reference/operator-ui/metrics.md)

### Measurements — `/explore`

One measurement across finished runs. When its test conditions vary,
the chart draws one [cell](../../reference/operator-ui/measurements.md#vocabulary)
per input set (the test conditions the measurement ran at): its
min/max bar, its mean ± 1σ box, a mean tick, its failure count and
dashed limit lines. With a single input set, the page opens on that
set's trend by day instead. Under the chart, a table lists one row per
cell, sorted by failures, then by margin to the nearest limit. When
other test phases are in view, development runs are hidden; the
**development hidden** chip beside the filters brings them back.

Use it to see which input set is closest to its limits and whether it
is drifting. Click a cell for its trend by day, then a day for its raw
values, then a raw row to open its run.

→ [Measurements reference](../../reference/operator-ui/measurements.md)

## DATA STORES

The raw streams behind the analytical views.

### Events — `/events`

The event log browser — every event the framework emitted, in
chronological order. Filters by Event type, Role, Since (time
cutoff), and row Limit; a specific session can be pinned via the URL. Useful for debugging "what actually
happened" when a run looks wrong.

→ [Events reference](../../reference/operator-ui/events.md)

### Channels — `/channels`

The channel store. One row per logged channel (a named time-series
written via `context.observe(key, value)`); click a row to see its
full time-series plot. The "what was the voltage doing over the
run" view.

→ [Channels list](../../reference/operator-ui/channels/list.md) ·
[Channels detail](../../reference/operator-ui/channels/detail.md)

### Files — `/files`

The file store. One row per captured artifact — scope screenshots,
vendor capture files, and byte streams written via `observe(...)` or
`files.stream`. Open a row to view or download the file. The "show me
the photo or capture this run saved" view.

→ [Files reference](../../reference/operator-ui/files.md)

## CONFIGURATION

The entities TesterKit tests against — stations, parts, fixtures,
instruments, tests, plus the visual designer that wires them
together.

### System Designer — `/designer` (experimental)

The interactive fixture-wiring surface. Pick a part, pick a
station, click a pin, click a channel — the page draws the wire and
shows the fixture YAML for it. Nothing is saved: copy the YAML into
a file under `fixtures/`.

![System Designer](../../_assets/operator-ui/tour/designer.png)

→ [System Designer reference](../../reference/operator-ui/designer.md)

### Stations — `/stations`

Browse stations; each station's page names the YAML file to edit. One station = one bench's worth
of instruments. The list page also picks up stations TesterKit has
seen in run history but doesn't have YAML for — tagged with a
`Configured` / `Observed` chip and filterable from the row above.

![Stations](../../_assets/operator-ui/tour/stations.png)

→ [Stations reference](../../reference/operator-ui/stations.md)

### Parts — `/parts`

Browse parts and edit them: **New** on the list and **Edit** on a part's page open
the part editor, and each part's page names its YAML file. One part = one UUT type
(part number + revision) with its pin map and characteristics.
Same `Configured` / `Observed` treatment as Stations — a part
number that appears in run history with no YAML shows up tagged
`Observed`.

![Parts](../../_assets/operator-ui/tour/parts.png)

→ [Parts reference](../../reference/operator-ui/parts.md)

### Fixtures — `/fixtures`

Browse fixtures; each fixture's page names the YAML file to edit. One fixture = the wiring
between a part's pins and a station's instrument channels. The
detail view's Diagram tab renders the connection map as Mermaid.

![Fixtures](../../_assets/operator-ui/tour/fixtures.png)

→ [Fixtures reference](../../reference/operator-ui/fixtures.md)

### Instruments — `/instruments`

Two tabs: **Catalog** (instrument types — the templates that
describe capabilities) and **Inventory** (physical assets — the
actual units on the bench with serial numbers and calibration
dates). The Inventory tab tags each asset `Configured`, `In use`, or
`Observed` — an instrument seen in run history but with no asset
YAML on the bench shows up as `Observed`.

![Instruments — Catalog tab](../../_assets/operator-ui/tour/instruments.png)

→ [Instruments reference](../../reference/operator-ui/instruments.md)

### UUTs — `/uuts`

The list of every UUT serial TesterKit has seen in run history. UUTs
aren't configured ahead of time — each serial is recorded as it's
tested — so every row comes from run history; no
`Configured` / `Observed` chip is needed. Columns: serial, part
number, lot, runs, passed, failed, last run.

![UUTs](../../_assets/operator-ui/tour/uuts.png)

### Tests — `/tests`

A flat table inventory of the test directories TesterKit discovered
under `tests/`. Click a row for the detail view at `/tests/<path>`:
the test source (read-only), plus a per-file `Launch Test` shortcut. The Launch Test form's
Test Path dropdown is populated from the same source.

![Tests](../../_assets/operator-ui/tour/tests.png)

→ [Tests reference](../../reference/operator-ui/tests.md)

### Profiles — `/profiles`

Browse the project's configured profiles. One profile = one named run
scenario: its phase, sequence, fixture and stations, plus the step overrides it
lays over the sequence. Loaded from `profiles/*.yaml`. Detail view shows the
profile's sequence with each step's limits and the layer each comes from, the
profile's own YAML, and a `Launch Test` shortcut that pre-fills
`?test_profile=<name>`.

![Profiles](../../_assets/operator-ui/tour/profiles.png)

## DOCUMENTATION

### Documentation — `/docs`

The in-app docs viewer. Renders the same Markdown corpus
[pragmatest.com](https://pragmatest.com/testerkit/docs) renders. Most
content is served locally; Mermaid diagrams load their renderer
from `cdn.jsdelivr.net`, so air-gapped benches see code blocks
where the diagrams would be.

![Documentation](../../_assets/operator-ui/tour/docs.png)

## Common starting points

- **"My run failed and I want to know why"** → Results list, click
  the failing run, drill into Steps. [Find flaky tests](../data/find-flaky-tests.md)
  walks the deeper diagnostic flow.
- **"Is yield trending down?"** → Metrics → Yield tab, filter by
  part or station.
- **"What did this channel look like during the failure?"** →
  Channels, click the channel, scroll to the run time-range.
- **"I need to wire up a new fixture"** → System Designer, pick
  part + station, click pins → click channels, then copy the YAML
  Preview into a file under `fixtures/`.

## See also

- [Per-screen reference pages](../../reference/operator-ui/) — the
  field-by-field detail behind everything above
- [Find flaky tests](../data/find-flaky-tests.md) — a task-driven recipe
  that combines Results + Metrics views
- [Compare two runs](../data/compare-runs.md) — diff two run records
  side-by-side using the Results view
