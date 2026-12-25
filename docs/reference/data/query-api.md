# Query API reference

The Query API is the public read path over TesterKit's materialized parquet stores. The operator-UI results, explore, and metrics pages read through it, the HTTP routes `/api/runs`, `/api/runs/{run_id}/steps`, and `/api/metrics/*` wrap it, and every `testerkit metrics …` CLI subcommand goes through it. Reach for these classes when you need analytics from Python — they handle the DuckDB Flight connection, schema, filtering, and pagination so your code stays in Pydantic models instead of raw SQL.

Three classes, one per materialized table. Every call goes through the runs DuckDB Flight daemon; constructing a query client spawns the daemon if it isn't already running and force-restarts it if its Flight server stops responding — you don't have to manage that lifecycle.

| Class | Table | Use for |
|---|---|---|
| [`RunsQuery`](#runsquery) | `runs` (one row per run) | Recent runs, per-run summary, run-level filters (phase, part, station, lot, outcome, date range) |
| [`StepsQuery`](#stepsquery) | `steps` (one row per pytest item × vector, plus container rows for class- and module-scoped step paths) | Step-level results, per-run step list, step-tree views, failure pareto by step |
| [`MeasurementsQuery`](#measurementsquery) | `measurements` view | Yield, Ppk, retest rates, parametric histograms, time-loss analytics |

Open one with no args to read the active project's data dir — resolution is `_data_dir=<path>` arg → project `testerkit.yaml` `data_dir:` → `TESTERKIT_HOME` env var → platform default. Pass `_data_dir=<path>` to point elsewhere. Always close it (the daemon ref-counts open clients):

```python
from testerkit.queries import RunsQuery

with RunsQuery() as q:
    recent = q.list_recent(limit=20, outcome="failed")
    for r in recent:
        print(r.run_id, r.uut_serial_number, r.outcome)
```

Row records returned by these methods live in [models.md](models.md) — see `RunRow`, `StepRow`, `StepNode`. Filter shapes (`FilterSet`, `FacetSpec`, `FacetOption`) also have field tables there.

For low-level DuckDB queries against the parquet files directly, see [Querying events](../../how-to/data/querying-events.md). The Query API is generally the better path — it shields you from schema renames and partition layout changes.

<!-- GENERATED:query-api-classes:start -->
## `RunsQuery`

Read-only client over the runs daemon's ``runs`` table.

Source: `testerkit.analysis.runs_query`. Import: `from testerkit.queries import RunsQuery`.

### `RunsQuery.close`

`close() → None`

Release daemon ref and close Flight client.

### `RunsQuery.index_built`

`index_built() → bool`

Whether the index has read every run file once. Until then a list can be missing runs, or be empty, while the files are still being read.

### `RunsQuery.list_recent`

`list_recent(limit: int = 50, *, offset: int = 0, include_incomplete: bool = False, phase: str | list[str] | None = None, part: str | list[str] | None = None, station: str | list[str] | None = None, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None, outcome: str | list[str] | None = None, serial: str | list[str] | None = None, since: str | None = None, until: str | None = None) → list[RunRow]`

Return one page of recent runs, most recent first.

### `RunsQuery.get`

`get(run_id: str) → RunRow | None`

Return the run ``run_id`` names; ``None`` if there is none.

### `RunsQuery.list_for_session`

`list_for_session(session_id: str, *, include_incomplete: bool = False) → list[RunRow]`

Return all runs sharing a ``session_id`` (multi-UUT siblings).

### `RunsQuery.pareto`

`pareto(*, group_by: str = 'uut_part_number', top_n: int = 10, phase: str | list[str] | None = None, part: str | list[str] | None = None, station: str | list[str] | None = None, since: str | None = None, until: str | None = None, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[dict[str, Any]]`

Pareto of failing runs grouped by ``group_by`` column.

### `RunsQuery.count`

`count(*, include_incomplete: bool = False, phase: str | list[str] | None = None, part: str | list[str] | None = None, station: str | list[str] | None = None, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None, outcome: str | list[str] | None = None, since: str | None = None, until: str | None = None) → int`

Total number of runs matching the same filters as :meth:`list_recent`.

### `RunsQuery.distinct_filter_values`

`distinct_filter_values() → dict[str, list[str]]`

Return distinct values for each filterable run column.

### `RunsQuery.refused_files`

`refused_files() → RefusedRunFiles`

Count the run files the index refused, by reason.

### `RunsQuery.refused_runs`

`refused_runs() → list[RefusedRun]`

The runs the index refused, newest first, each with who it is and the real cause.

### `RunsQuery.count_by_outcome`

`count_by_outcome() → dict[str, int]`

Return ``{outcome: count}`` over all runs.

### `RunsQuery.usage_stats`

`usage_stats(by: str) → list[dict[str, Any]]`

Aggregate run stats grouped by a column, entirely in SQL.

### `RunsQuery.describe_columns`

`describe_columns() → ColumnSchema`

Return the ``runs`` table's column schema.

## `StepsQuery`

Read-only client over the runs daemon's ``steps`` table.

Source: `testerkit.analysis.steps_query`. Import: `from testerkit.queries import StepsQuery`.

### `StepsQuery.close`

`close() → None`

Release daemon ref and close Flight client.

### `StepsQuery.list_for_run`

`list_for_run(run_id: str, *, include_incomplete: bool = False, step_section: str | list[str] | None = None) → list[StepRow]`

Return the LOGICAL step rows for a run, ordered by ``step_index``.

### `StepsQuery.list_vectors_for_run`

`list_vectors_for_run(run_id: str, *, include_incomplete: bool = False, step_section: str | list[str] | None = None) → list[StepRow]`

Return the condition-point (vector) rows for a run.

### `StepsQuery.pareto`

`pareto(*, top_n: int = 10, phase: str | list[str] | None = None, part: str | list[str] | None = None, station: str | list[str] | None = None, since: str | None = None, until: str | None = None, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[dict[str, Any]]`

Failure pareto of failing steps grouped by ``step_path``.

### `StepsQuery.list_for_session`

`list_for_session(session_id: str, *, include_incomplete: bool = False, step_section: str | list[str] | None = None) → list[StepRow]`

Return every step row across every run sharing a ``session_id``.

### `StepsQuery.tree_for_run`

`tree_for_run(run_id: str, *, include_incomplete: bool = False) → list[StepNode]`

Return the step tree for a run, built from ``step_path``.

### `StepsQuery.describe_columns`

`describe_columns() → ColumnSchema`

Return the ``steps`` table's column schema.

## `MeasurementsQuery`

Read-only client over the runs DuckDB daemon's ``measurements`` view.

Source: `testerkit.analysis.measurements_query`. Import: `from testerkit.queries import MeasurementsQuery`.

### `MeasurementsQuery.development_hidden`

`development_hidden(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → bool`

Whether the analytics hide ``development`` for these filters: no phase given and the data in view holds another phase (what a "development hidden" chip reports).

### `MeasurementsQuery.only_development_in_view`

`only_development_in_view(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → bool`

Whether, with no phase given, the analytics show ``development`` because it is the only phase the data in view holds (and the view holds some).

### `MeasurementsQuery.close`

`close() → None`

Release daemon ref and close Flight client.

### `MeasurementsQuery.yield_summary`

`yield_summary(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[YieldRow]`

Yield summary: FPY, final yield, total yield, run counts, duration stats.

### `MeasurementsQuery.yield_overall`

`yield_overall(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → YieldRow | None`

Pooled yield metrics over the entire filtered set — no grouping.

### `MeasurementsQuery.pareto`

`pareto(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, top_n: int = 10, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[ParetoRow]`

Failure pareto analysis: top failure modes by count.

### `MeasurementsQuery.ppk`

`ppk(field: str | FieldRef | None = None, *, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, min_samples: int = 10, lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[PpkRow]`

Process performance (Ppk/Pp) per measurement.

### `MeasurementsQuery.trend`

`trend(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[TrendRow]`

Yield trend over time.

### `MeasurementsQuery.retest`

`retest(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[RetestRow]`

Retest rates: how often UUTs require multiple attempts.

### `MeasurementsQuery.time_loss`

`time_loss(*, part: str | list[str] | None = None, station: str | list[str] | None = None, phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', lot: str | list[str] | None = None, profile: str | list[str] | None = None, sequence: str | list[str] | None = None) → list[TimeLossRow]`

Time lost to failures and errors.

### `MeasurementsQuery.describe_columns`

`describe_columns() → ColumnSchema`

Return the plottable column schema — curated fixed columns plus role-keyed fields.

### `MeasurementsQuery.parametric`

`parametric(*, y: str | FieldRef, x: str | FieldRef, filters: FilterSet | None = None, group_by: str | FieldRef | None = None, limit: int = 5000, include_incomplete: bool = False) → list[ParametricRow]`

Y vs X scatter/line points over measurements, optionally split by ``group_by``.

### `MeasurementsQuery.histogram`

`histogram(*, field: str | FieldRef, bins: int = 30, group_by: str | FieldRef | None = None, filters: FilterSet | None = None) → list[HistogramRow]`

Distribution of one field's values, bucketed into ``bins`` bins.

### `MeasurementsQuery.latest_run_limits`

`latest_run_limits(*, x: str | FieldRef, filters: FilterSet | None = None) → list[LimitBandRow]`

Limit envelope from the most recent run, keyed by the chart's X.

### `MeasurementsQuery.input_set_cells`

`input_set_cells(request: InputSetCellsRequest) → list[InputSetCell]`

Cells of one measurement identity over a window of station days.

### `MeasurementsQuery.input_set_days`

`input_set_days(request: InputSetCellsRequest) → list[MeasurementDaySummaryRow]`

The cells of :meth:`input_set_cells` one station day at a time: the day rows of the local ``measurements_day_summary`` view under the same filters (no default phase filter, final attempts unless ``request.include_retried``), unfolded, oldest day first. A cell's trend is its rows across the days.

### `MeasurementsQuery.input_sets`

`input_sets(identity: MeasurementIdentity) → list[InputSetsCatalogRow]`

The input sets seen on one measurement identity: each one's short code (the ``input_set_code`` a cell carries) and its full canonical set, a JSON list of input entries (name, pin, typed value, unit). Read from the local ``input_sets_catalog`` view; count-free and all-time.

### `MeasurementsQuery.measurement_identities`

`measurement_identities(*, part: str | None = None, station: str | None = None) → list[MeasurementCombinationsCatalogRow]`

The measurement identities (step, name, characteristic ID, pin) seen on each part and station, narrowed to ``part`` and ``station`` when given. Count-free and all-time; the picker's catalog.

### `MeasurementsQuery.station_day_label`

`station_day_label(*, part: str | list[str] | None = None, station: str | list[str] | None = None, since: str | None = None, until: str | None = None) → StationDayLabel`

The label for the station days of the runs of ``part`` and ``station`` (each a value or a list of values; each narrows when given and non-empty; exact match) whose station day falls in ``since`` .. ``until`` (``YYYY-MM-DD``, inclusive; the same station days as the view's window): ``Day (station time, America/Los_Angeles)`` for one zone name, ``Day (station time, UTC−07:00)`` for one offset and no name, ``Day (station time)`` for offsets that differ across a DST change, ``Day (each station's local time)`` for several zones, and ``UTC day`` when none of the runs recorded an offset. When only some runs recorded one, ``; older runs in UTC`` ends the parenthesis (``Day (station time, America/Los_Angeles; older runs in UTC)``). Runs outside the window add nothing, so older runs before ``since`` do not add that suffix. All-time when no bound is given.

### `MeasurementsQuery.input_set_values`

`input_set_values(request: InputSetValuesRequest) → list[InputSetValueRow]`

The raw measurement rows of one input set (``request.input_set_code``).

### `MeasurementsQuery.distinct_values`

`distinct_values(column: str, *, role: FieldRole | str | None = None, filters: FilterSet | None = None, exclude_self: bool = True, limit: int = 500) → list[FacetOption]`

Return distinct values for ``column`` with their counts.

### `MeasurementsQuery.summary_counts`

`summary_counts(*, filters: FilterSet | None = None) → SummaryCounts`

Cardinality stats for the filter section's badge.
<!-- GENERATED:query-api-classes:end -->

## Chart limits on the HTTP routes

The `MeasurementsQuery` methods return everything that matches. The HTTP routes behind the measurement chart bound their answers, and refuse a request past a bound with a 422 instead of answering part of it. Three settings, read at request time and checked when the app starts:

| Setting | Default | Applies to |
|---|---|---|
| `TESTERKIT_MEASUREMENTS_CELL_LIMIT` | `5000` | `POST /api/metrics/input-set-cells` and each request of `POST /api/metrics/input-set-cells/batch`: the most cells one request may match. `POST /api/metrics/input-set-days`: the most day rows one request may match, since a trend draws one point per row. 5,000 is what a browser draws in about 0.14 s. |
| `TESTERKIT_MEASUREMENTS_TREND_LIMIT` | `10` | `POST /api/metrics/input-set-days`: the most input sets (`input_set_codes`) one request may name. The route requires at least one, so a trend draws at most this many input sets. A day row is one per input set, part, station, phase, sequence, outcome, attempt, limit set and day, so the rows grow with the scopes and days as well, and the cell limit bounds them. |
| `TESTERKIT_MEASUREMENTS_BATCH_LIMIT` | `150` | `POST /api/metrics/input-set-cells/batch`: the most requests one call may hold, checked before any query. Measured on the generated BigQuery statement of the cloud route, a typical request is about 1.8 KB and a worst realistic one (a 200-character step path, four phases, ten input sets, every filter) about 2.4 KB, so 150 requests are about 360 KB, three times under BigQuery's 1 MB query-text limit. A client with more requests sends several batch calls. |

A value that is not a whole number of at least 1 stops the app at startup. A refusal is a 422 `request-not-valid` problem object whose `detail` names what to narrow; a refusal inside a batch names the request (`#/requests/2`), and one past the batch limit names `#/requests`. The `testerkit_input_set_cells` and `testerkit_input_set_days` MCP tools apply the same cell, trend and day-row limits and return the same object as a tool error; there is no batch tool. The batch route takes `{"requests": [...]}`, each entry a cells request, and returns `{"data": [...]}` with one single-route response per request, in order. The drill-down route (`/api/metrics/input-set-values`) takes one `input_set_code` and rejects `input_set_codes`.

## When the Query API doesn't cover what you need

The three classes above expose the methods the UI, HTTP routes, and `testerkit metrics` CLI use. If you hit a query the Query API doesn't have, the right move is to add the method to the class so every consumer benefits — not to drop to raw SQL inside your test code. File the gap; the surface is meant to grow.

For one-off ad-hoc exploration outside production code, raw DuckDB recipes live on [Querying events](../../how-to/data/querying-events.md), which also covers the on-disk parquet layout and the `record_type` discriminator that lets one file carry run / step / vector rows (measurements are nested under the vector rows).

## See also

- [Models](models.md) — `RunRow`, `StepRow`, `StepNode`, `FilterSet`, `FacetSpec`, `FacetOption`, `SummaryCounts`, `ParametricRow`, `HistogramRow`
- [Data stores](../../concepts/data/data-stores.md) — what feeds these tables
- [Parquet schema](parquet-schema.md) — the column shape underneath
- [API reference](../runtime/api.md) — HTTP endpoints that wrap the Query API
- [Querying events](../../how-to/data/querying-events.md) — raw DuckDB recipes
- [CLI reference](../cli.md) — `testerkit metrics …` subcommands (CLI surface for `MeasurementsQuery`)
