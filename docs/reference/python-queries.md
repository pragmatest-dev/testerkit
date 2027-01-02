# Query API

Every class and method of `testerkit.queries`.

<!-- GENERATED:python-queries:start -->
While the [index](../data/manage-data.md#index-rebuild) of a store is being built, a query waits, gives one warning, and raises `testerkit.IndexNotReadyError` if no further file is read for 60 seconds. `index_built()` says whether it is complete, without waiting.

## Runs

### `RunsQuery`

See [Query from Python](../analysis/query-from-python.md).

Read-only client over the runs service's `runs` table.

`RunsQuery()`

#### `RunsQuery.close`

`RunsQuery.close()`

Release service ref and close Flight client.

#### `RunsQuery.configuration_runs`

`RunsQuery.configuration_runs(*, project: str | None, kind: str | None = None, definitions: tuple[str, ...] = ()) → list[ConfigurationRuns]`

The ended runs of one project, grouped by what they used and by unit.

#### `RunsQuery.count`

`RunsQuery.count(*, include_incomplete: bool = False, test_phase: str | list[str] | None = None, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None, outcome: str | list[str] | None = None, since: str | None = None, until: str | None = None, uut_serial_number: str | list[str] | None = None, station_definition: str | list[str] | None = None, instrument_role: str | list[str] | None = None, instrument_serial_number: str | list[str] | None = None, project_name: str | list[str] | None = None, git_remote: str | list[str] | None = None) → int`

Total number of runs matching the same filters as `list_recent`.

#### `RunsQuery.count_by_outcome`

`RunsQuery.count_by_outcome() → dict[str, int]`

Return `{outcome: count}` over all runs.

#### `RunsQuery.describe_columns`

`RunsQuery.describe_columns() → ColumnSchema`

Return the `runs` table's column schema.

#### `RunsQuery.distinct_filter_values`

`RunsQuery.distinct_filter_values() → dict[str, list[str]]`

Return distinct values for each filterable run column.

#### `RunsQuery.get`

`RunsQuery.get(run_id: str) → RunRow | None`

Return the run `run_id` names; `None` if there is none.

#### `RunsQuery.index_built`

`RunsQuery.index_built() → bool`

Whether the runs index is built, without waiting for it.

#### `RunsQuery.instruments`

`RunsQuery.instruments(run_id: str) → list[InstrumentView]`

The instruments run `run_id` recorded, one for each role.

#### `RunsQuery.list_for_session`

`RunsQuery.list_for_session(session_id: str, *, include_incomplete: bool = False) → list[RunRow]`

Return all runs sharing a `session_id` (multi-UUT siblings).

#### `RunsQuery.list_recent`

`RunsQuery.list_recent(limit: int = 50, *, offset: int = 0, include_incomplete: bool = False, test_phase: str | list[str] | None = None, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None, outcome: str | list[str] | None = None, uut_serial_number: str | list[str] | None = None, station_definition: str | list[str] | None = None, instrument_role: str | list[str] | None = None, instrument_serial_number: str | list[str] | None = None, since: str | None = None, until: str | None = None, without_part: bool = False, project_name: str | list[str] | None = None, git_remote: str | list[str] | None = None) → list[RunRow]`

Return one page of recent runs, most recent first.

#### `RunsQuery.pareto`

`RunsQuery.pareto(*, group_by: str = 'uut_part_number', top_n: int = 10, test_phase: str | list[str] | None = None, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, since: str | None = None, until: str | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[dict[str, Any]]`

Pareto of failing runs grouped by `group_by` column.

#### `RunsQuery.refused_files`

`RunsQuery.refused_files() → RefusedRunFiles`

Count the runs that are not in the lists, by reason.

#### `RunsQuery.refused_runs`

`RunsQuery.refused_runs() → list[RefusedRun]`

The runs the index refused, newest first, each with who it is and the real cause.

#### `RunsQuery.usage_stats`

`RunsQuery.usage_stats(by: str) → list[dict[str, Any]]`

Aggregate run stats grouped by a column, entirely in SQL.

## Steps

### `StepsQuery`

See [Query from Python](../analysis/query-from-python.md).

Read-only client over the runs service's `steps` table.

`StepsQuery()`

#### `StepsQuery.close`

`StepsQuery.close()`

Release service ref and close Flight client.

#### `StepsQuery.describe_columns`

`StepsQuery.describe_columns() → ColumnSchema`

Return the `steps` table's column schema.

#### `StepsQuery.list_for_run`

`StepsQuery.list_for_run(run_id: str, *, include_incomplete: bool = False, step_section: str | list[str] | None = None) → list[StepRow]`

Return the LOGICAL step rows for a run, ordered by `step_index`.

#### `StepsQuery.list_for_session`

`StepsQuery.list_for_session(session_id: str, *, include_incomplete: bool = False, step_section: str | list[str] | None = None) → list[StepRow]`

Return every step row across every run sharing a `session_id`.

#### `StepsQuery.list_vectors_for_run`

`StepsQuery.list_vectors_for_run(run_id: str, *, include_incomplete: bool = False, step_section: str | list[str] | None = None) → list[StepRow]`

Return the vector rows for a run.

#### `StepsQuery.pareto`

`StepsQuery.pareto(*, top_n: int = 10, test_phase: str | list[str] | None = None, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, since: str | None = None, until: str | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[dict[str, Any]]`

Failure pareto of failing steps grouped by `step_path`, and without a sequence by `step_target` too.

#### `StepsQuery.tree_for_run`

`StepsQuery.tree_for_run(run_id: str, *, include_incomplete: bool = False) → list[StepNode]`

Return the step tree for a run, built from `step_path`.

## Measurements

### `MeasurementsQuery`

See [Query from Python](../analysis/query-from-python.md).

Read-only client over the runs DuckDB service's `measurements` view.

`MeasurementsQuery()`

#### `MeasurementsQuery.close`

`MeasurementsQuery.close()`

Release service ref and close Flight client.

#### `MeasurementsQuery.describe_columns`

`MeasurementsQuery.describe_columns() → ColumnSchema`

Return the plottable column schema — curated fixed columns plus role-keyed fields.

#### `MeasurementsQuery.development_hidden`

`MeasurementsQuery.development_hidden(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None, readings_only: bool = False) → bool`

Whether the analytics hide `development` for these filters: no phase given and the data in view holds another phase (what a "development hidden" chip reports).

#### `MeasurementsQuery.distinct_values`

`MeasurementsQuery.distinct_values(column: str, *, role: FieldRole | str | None = None, filters: FilterSet | None = None, exclude_self: bool = True, limit: int = 500) → list[FacetOption]`

Return distinct values for `column` with their counts.

#### `MeasurementsQuery.histogram`

`MeasurementsQuery.histogram(*, field: str | FieldRef, bins: int = 30, group_by: str | FieldRef | None = None, filters: FilterSet | None = None) → list[HistogramRow]`

Distribution of one field's values, bucketed into `bins` bins.

#### `MeasurementsQuery.input_set_cells`

`MeasurementsQuery.input_set_cells(request: InputSetCellsRequest) → list[InputSetCell]`

Cells of one measurement identity over a window of station days.

#### `MeasurementsQuery.input_set_days`

`MeasurementsQuery.input_set_days(request: InputSetCellsRequest) → list[MeasurementDaySummaryRow]`

#### `MeasurementsQuery.input_set_values`

`MeasurementsQuery.input_set_values(request: InputSetValuesRequest, *, with_run_id: str | None = None) → list[InputSetValueRow]`

The raw measurement rows of one input set (`request.input_set_code`).

#### `MeasurementsQuery.input_sets`

`MeasurementsQuery.input_sets(identity: MeasurementIdentity) → list[InputSetsCatalogRow]`

The input sets seen on one measurement identity: each one's short code (the `input_set_code` a cell carries) and its full canonical set, a JSON list of input entries (name, pin, typed value, unit).

#### `MeasurementsQuery.latest_run_limits`

`MeasurementsQuery.latest_run_limits(*, x: str | FieldRef, filters: FilterSet | None = None) → list[LimitBandRow]`

Limit envelope from the most recent run, keyed by the chart's X.

#### `MeasurementsQuery.measurement_identities`

`MeasurementsQuery.measurement_identities(*, uut_part_number: str | None = None, station_hostname: str | None = None, station_definition: str | None = None) → list[MeasurementCombinationsCatalogRow]`

The measurement identities (step, name, characteristic ID, pin) seen on each part, hostname and station definition, narrowed to `uut_part_number`, `station_hostname` and `station_definition` when given.

#### `MeasurementsQuery.only_development_in_view`

`MeasurementsQuery.only_development_in_view(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None, readings_only: bool = False) → bool`

Whether, with no phase given, the analytics show `development` because it is the only phase the data in view holds (and the view holds some).

#### `MeasurementsQuery.parametric`

`MeasurementsQuery.parametric(*, y: str | FieldRef, x: str | FieldRef, filters: FilterSet | None = None, group_by: str | FieldRef | None = None, limit: int = 5000, include_incomplete: bool = False) → list[ParametricRow]`

Y vs X scatter/line points over measurements, optionally split by `group_by`.

#### `MeasurementsQuery.pareto`

`MeasurementsQuery.pareto(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, top_n: int = 10, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[ParetoRow]`

Failure pareto analysis: top failure modes by count.

#### `MeasurementsQuery.ppk`

`MeasurementsQuery.ppk(field: str | FieldRef | None = None, *, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, min_samples: int = 10, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None, readings: ReadingChoice = 'first') → list[PpkRow]`

Process performance (Ppk/Pp) per measurement.

#### `MeasurementsQuery.retest`

`MeasurementsQuery.retest(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[RetestRow]`

Retest rates: the units that were attempted more than once.

#### `MeasurementsQuery.station_day_label`

`MeasurementsQuery.station_day_label(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, since: str | None = None, until: str | None = None) → StationDayLabel`

The label for the station days of the runs of `uut_part_number`, `station_hostname` and `station_definition` (each a value or a list of values; each narrows when given and non-empty; exact match) whose station day falls in `since` ..

#### `MeasurementsQuery.summary_counts`

`MeasurementsQuery.summary_counts(*, filters: FilterSet | None = None) → SummaryCounts`

Cardinality stats for the filter section's badge.

#### `MeasurementsQuery.time_loss`

`MeasurementsQuery.time_loss(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[TimeLossRow]`

Time lost to failures and errors.

#### `MeasurementsQuery.trend`

`MeasurementsQuery.trend(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[TrendRow]`

Yield trend over time.

#### `MeasurementsQuery.yield_by_sequence`

`MeasurementsQuery.yield_by_sequence(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[YieldRow]`

One pooled yield row per sequence, by name.

#### `MeasurementsQuery.yield_overall`

`MeasurementsQuery.yield_overall(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → YieldRow | None`

Pooled yield metrics over the entire filtered set — no grouping.

#### `MeasurementsQuery.yield_summary`

`MeasurementsQuery.yield_summary(*, uut_part_number: str | list[str] | None = None, station_hostname: str | list[str] | None = None, station_definition: str | list[str] | None = None, test_phase: str | list[str] | None = None, since: str | None = None, until: str | None = None, period: str = 'day', uut_lot_number: str | list[str] | None = None, profile_id: str | list[str] | None = None, sequence_id: str | list[str] | None = None) → list[YieldRow]`

Yield summary: FPY, final yield, total yield, run counts, duration stats.

## Events

### `EventStore`

See [Read events](../data/read-events.md).

Storage-agnostic event API.

`EventStore()`

#### `EventStore.caught_up`

`EventStore.caught_up() → bool`

Whether the events service has read every event file on disk into its index.

#### `EventStore.close`

`EventStore.close()`

Stop watchers, release resources.

#### `EventStore.emit`

`EventStore.emit(event: EventBase, *, session_id: UUID | None = None)`

Write an event to its session's log and push it to DuckDB.

#### `EventStore.events`

`EventStore.events(*, session_id: UUID | None = None, run_id: UUID | None = None, event_type: str | None = None, instrument_role: str | None = None, since: datetime | str | None = None, until: str | None = None, until_event_number: int | None = None, limit: int | None = None, run_id_prefix: str | None = None, session_id_prefix: str | None = None, flush: bool = True) → list[dict]`

Query events from the DuckDB index via Flight.

#### `EventStore.events_dir`

Read-only attribute.

The folder this store's event files are in.

#### `EventStore.events_for_unmaterialized_runs`

`EventStore.events_for_unmaterialized_runs(*, since: datetime | None = None, until: str | None = None, until_event_number: int | None = None) → list[dict]`

Return events for runs that have `RunStarted` but no `RunMaterialized`.

#### `EventStore.files_not_taken`

`EventStore.files_not_taken(paths: list[Path]) → list[Path]`

`ingest_files`, giving the files whose events the index still does not hold: those it could not read.

#### `EventStore.flush`

`EventStore.flush()`

Flush all buffered events to IPC files and Flight.

#### `EventStore.get_event_log`

`EventStore.get_event_log(session_id: UUID) → EventLog`

Get or create the EventLog of a session this process runs.

#### `EventStore.get_shared`

`EventStore.get_shared(data_dir: Path | None = None) → EventStore`

Return a process-wide shared instance for `data_dir`.

#### `EventStore.index_built`

`EventStore.index_built() → bool`

Whether the events index is built, without waiting for it.

#### `EventStore.ingest_files`

`EventStore.ingest_files(paths: list[Path]) → bool`

Have the events service read the event files at *paths* into its index now.

#### `EventStore.on_event`

`EventStore.on_event(callback: Callable[[dict], None], *, event_type: str | None = None, instrument_role: str | None = None, session_id: UUID | None = None, run_id: UUID | None = None, since: datetime | str | None = None, replay: str = 'matching') → Callable[[], None]`

Catch-up subscription.

#### `EventStore.open_prompt_events`

`EventStore.open_prompt_events(*, session_id: UUID | None = None, run_id: UUID | None = None) → list[dict]`

The `prompt.opened` events of the questions open now, from ONE query.

#### `EventStore.sessions`

`EventStore.sessions(*, session_id: UUID | None = None, since: datetime | str | None = None, limit: int | None = None) → list[dict]`

List known sessions with metadata from SessionStarted events.

### `Store`

See [Data stores](../data/data-stores.md).

Structural protocol for stores with an optional-close lifecycle.

#### `Store.close`

`Store.close()`

## Field references

### `FieldRef`

See [Explore measurements](../analysis/explore-measurements.md).

Reference to a named field, identified by (role, name).

| Field | Type | Default | Meaning |
|---|---|---|---|
| `name` | str | required | Name of the value. |
| `role` | `input` or `output` or `measurement` | required | What the value is: an `input`, an `output` or a `measurement`. |
| `value_type` | str or None |  | Type of the value, needed only when one name has values of several types. |

#### `FieldRef.input`

`FieldRef.input(name: str, value_type: str | None = None) → FieldRef`

#### `FieldRef.measurement`

`FieldRef.measurement(name: str, value_type: str | None = None) → FieldRef`

#### `FieldRef.output`

`FieldRef.output(name: str, value_type: str | None = None) → FieldRef`

### `FieldRole`

See [Explore measurements](../analysis/explore-measurements.md).

Which role a recorded field plays in a measurement vector.

| Value |
|---|
| `input` |
| `output` |
| `measurement` |

### `ColumnSchema`

See [Explore measurements](../analysis/explore-measurements.md).

Return type of `MeasurementsQuery.describe_columns()`.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `fields` | list[object] | required | Inputs, outputs and measurements that the runs have. |
| `fixed` | list[object] | required | Columns that every measurement has. |
<!-- GENERATED:python-queries:end -->
