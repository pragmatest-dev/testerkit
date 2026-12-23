# Event types reference

Every record in the TesterKit event log inherits from `EventBase`. This page enumerates every event class, its `event_type` discriminator string, and the fields the class adds beyond the base.

The tables below are generated from source — `src/testerkit/data/events.py`. To regenerate after touching the models, run:

```bash
uv run python scripts/generate_reference_docs.py event-types
```

The pre-commit hook runs the same generator in `--check` mode, so source / docs drift fails the commit.

## Base fields (every event)

<!-- GENERATED:event-types-base-fields:start -->
| Field | Type | Default |
|---|---|---|
| `id` | `UUID` | *via* `uuid4()` |
| `occurred_at` | `datetime` | *via* `_utcnow()` |
| `received_at` | `datetime \| None` | `None` |
| `session_id` | `UUID` | *via* `uuid4()` |
| `run_id` | `UUID \| None` | `None` |
| `derived` | `bool` | `False` |
| `replicated` | `bool` | `False` |
<!-- GENERATED:event-types-base-fields:end -->

`event_type` is the discriminator — every subclass declares it as a `Literal` with a fixed string value (shown as the section heading below).

<!-- GENERATED:event-types-by-category:start -->
## Session events

### `session.started` — `SessionStarted`

Emitted once at the start of a session (interactive or test orchestrator).

| Field | Type | Default |
|---|---|---|
| `session_type` | `str` | `'test_run'` |
| `station_definition` | `str \| None` | `None` |
| `station_name` | `str \| None` | `None` |
| `station_location` | `str \| None` | `None` |
| `station_hostname` | `str \| None` | `None` |
| `machine_id` | `str \| None` | `None` |
| `pid` | `int \| None` | `None` |
| `client` | `str` | *via* `_detect_client()` |
| `operator_id` | `str \| None` | `None` |
| `operator_name` | `str \| None` | `None` |
| `fixture_definition` | `str \| None` | `None` |
| `site_count` | `int` | `1` |
| `site_names` | `list[str \| None]` | `[]` |
| `process_uuid` | `str \| None` | `None` |
| `idle_lease_seconds` | `float \| None` | `None` |
| `abandon_grace_seconds` | `float \| None` | `None` |
| `abandon_reason` | `str \| None` | `None` |

### `session.ended` — `SessionEnded`

Emitted at the end of a session. Must NOT carry run_id.

| Field | Type | Default |
|---|---|---|
| `reason` | `str \| None` | `None` |

## Run events

### `run.started` — `RunStarted`

Emitted once per test run. Contains full run context.

| Field | Type | Default |
|---|---|---|
| `station_definition` | `str \| None` | `None` |
| `station_name` | `str \| None` | `None` |
| `station_location` | `str \| None` | `None` |
| `station_hostname` | `str \| None` | `None` |
| `station_serial_number` | `str \| None` | `None` |
| `station_manufacturer` | `str \| None` | `None` |
| `station_model` | `str \| None` | `None` |
| `site_index` | `int` | `0` |
| `site_name` | `str \| None` | `None` |
| `station_utc_offset_minutes` | `int \| None` | `None` |
| `station_timezone` | `str \| None` | `None` |
| `machine_id` | `str \| None` | `None` |
| `config_hash` | `str \| None` | `None` |
| `pid` | `int \| None` | `None` |
| `client` | `str` | *via* `_detect_client()` |
| `uut_serial_number` | `str` | `''` |
| `uut_part_number` | `str \| None` | `None` |
| `uut_revision` | `str \| None` | `None` |
| `uut_lot_number` | `str \| None` | `None` |
| `uut_identity_source` | `str \| None` | `None` |
| `part_definition` | `str \| None` | `None` |
| `part_name` | `str \| None` | `None` |
| `part_revision` | `str \| None` | `None` |
| `operator_id` | `str \| None` | `None` |
| `operator_name` | `str \| None` | `None` |
| `fixture_definition` | `str \| None` | `None` |
| `fixture_serial_number` | `str \| None` | `None` |
| `fixture_manufacturer` | `str \| None` | `None` |
| `fixture_model` | `str \| None` | `None` |
| `test_phase` | `str \| None` | `None` |
| `sequence_id` | `str \| None` | `None` |
| `profile_id` | `str \| None` | `None` |
| `project_name` | `str \| None` | `None` |
| `git_commit` | `str \| None` | `None` |
| `git_branch` | `str \| None` | `None` |
| `git_remote` | `str \| None` | `None` |
| `environment_json` | `str \| None` | `None` |

### `run.ended` — `RunEnded`

Emitted at the end of a test run.

| Field | Type | Default |
|---|---|---|
| `outcome` | `str \| None` | `None` |
| `message` | `str \| None` | `None` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |
| `input_units` | `dict[str, str]` | `{}` |
| `output_units` | `dict[str, str]` | `{}` |
| `output_pins` | `dict[str, str]` | `{}` |
| `input_source_methods` | `dict[str, str]` | `{}` |
| `output_source_methods` | `dict[str, str]` | `{}` |

### `run.materialized` — `RunMaterialized`

Emitted by a materializer after a run's state has been written to a durable, query-optimized backend.

| Field | Type | Default |
|---|---|---|
| `materializer` | `str` | *required* |
| `destination` | `str` | *required* |
| `materialized_at` | `datetime` | *via* `_utcnow()` |
| `row_counts` | `dict[str, int] \| None` | `None` |

## Site (multi-UUT) events

### `site.started` — `SiteStarted`

Emitted when a UUT site begins execution.

| Field | Type | Default |
|---|---|---|
| `site_index` | `int` | *required* |
| `site_name` | `str \| None` | `None` |
| `uut_serial_number` | `str` | *required* |

### `site.completed` — `SiteCompleted`

Emitted when a UUT site finishes execution.

| Field | Type | Default |
|---|---|---|
| `site_index` | `int` | *required* |
| `site_name` | `str \| None` | `None` |
| `outcome` | `str` | *required* |
| `error_message` | `str \| None` | `None` |

### `sync.arrived` — `SyncArrived`

Nothing emits this any more; it exists only to read older event logs.

| Field | Type | Default |
|---|---|---|
| `site_index` | `int` | *required* |
| `name` | `str` | *required* |

### `sync.release` — `SyncRelease`

Nothing emits this any more; it exists only to read older event logs.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |

## Fixture events

### `fixture.instrument_connected` — `InstrumentConnected`

Emitted when an instrument is connected and identified.

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `definition` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `resource_name` | `str` | *required* |
| `protocol` | `str` | `'visa'` |
| `manufacturer` | `str \| None` | `None` |
| `model` | `str \| None` | `None` |
| `serial_number` | `str \| None` | `None` |
| `firmware` | `str \| None` | `None` |
| `cal_due` | `str \| None` | `None` |
| `cal_last` | `str \| None` | `None` |
| `cal_certificate` | `str \| None` | `None` |
| `cal_lab` | `str \| None` | `None` |
| `identity_source` | `Literal['reported', 'config', 'none'] \| None` | `None` |
| `cal_source` | `Literal['reported', 'config', 'none'] \| None` | `None` |
| `mocked` | `bool` | `False` |
| `connected` | `bool` | `False` |

### `fixture.identity_verified` — `IdentityVerified`

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `expected` | `dict[str, Any]` | `{}` |
| `actual` | `dict[str, Any]` | `{}` |
| `matches` | `bool` | `True` |
| `mismatches` | `list[str]` | `[]` |

### `fixture.calibration_warning` — `CalibrationWarning`

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `definition` | `str \| None` | `None` |
| `serial_number` | `str \| None` | `None` |
| `days_until_due` | `int \| None` | `None` |
| `message` | `str` | `''` |

### `fixture.uut_scanned` — `UutScanned`

| Field | Type | Default |
|---|---|---|
| `uut_serial_number` | `str` | *required* |
| `scan_source` | `str \| None` | `None` |

### `fixture.instrument_disconnected` — `InstrumentDisconnected`

Emitted when an instrument is disconnected during teardown.

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `definition` | `str \| None` | `None` |
| `serial_number` | `str \| None` | `None` |

## Test events

### `test.step_started` — `StepStarted`

| Field | Type | Default |
|---|---|---|
| `step_name` | `str` | *required* |
| `step_index` | `int` | *required* |
| `step_path` | `str` | `''` |
| `description` | `str \| None` | `None` |
| `vector_index` | `int \| None` | `None` |
| `vector_outer_index` | `int \| None` | `None` |
| `retry` | `int` | `0` |
| `inputs` | `dict[str, Any]` | `{}` |
| `input_units` | `dict[str, str]` | `{}` |
| `step_type` | `str \| None` | `None` |
| `step_section` | `str \| None` | `None` |
| `step_target` | `str \| None` | `None` |

### `test.step_ended` — `StepEnded`

| Field | Type | Default |
|---|---|---|
| `step_name` | `str` | *required* |
| `step_index` | `int` | *required* |
| `step_path` | `str` | `''` |
| `outcome` | `str \| None` | `None` |
| `message` | `str \| None` | `None` |
| `vector_index` | `int \| None` | `None` |
| `vector_outer_index` | `int \| None` | `None` |
| `retry` | `int` | `0` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |
| `input_units` | `dict[str, str]` | `{}` |
| `output_units` | `dict[str, str]` | `{}` |
| `output_pins` | `dict[str, str]` | `{}` |
| `input_source_methods` | `dict[str, str]` | `{}` |
| `output_source_methods` | `dict[str, str]` | `{}` |
| `step_type` | `str \| None` | `None` |
| `step_section` | `str \| None` | `None` |
| `step_target` | `str \| None` | `None` |

### `test.vector_started` — `VectorStarted`

An in-body loop vector is entered (Mode 2: the ``vectors`` fixture or a ``run_vector`` loop). One per iteration, so every vector — including ones that record no measurement — announces itself, closing the data-less-vector gap and the offline/streaming drift.

| Field | Type | Default |
|---|---|---|
| `step_name` | `str` | *required* |
| `step_index` | `int` | *required* |
| `step_path` | `str` | `''` |
| `vector_index` | `int` | `0` |
| `vector_outer_index` | `int \| None` | `None` |
| `retry` | `int` | `0` |
| `step_retry` | `int` | `0` |
| `inputs` | `dict[str, Any]` | `{}` |
| `input_units` | `dict[str, str]` | `{}` |
| `step_target` | `str \| None` | `None` |

### `test.vector_ended` — `VectorEnded`

Completion of an in-body loop vector (Mode 2). Carries the vector's verdict and its observations, mirroring ``StepEnded`` at vector grain.

| Field | Type | Default |
|---|---|---|
| `step_name` | `str` | *required* |
| `step_index` | `int` | *required* |
| `step_path` | `str` | `''` |
| `vector_index` | `int` | `0` |
| `vector_outer_index` | `int \| None` | `None` |
| `retry` | `int` | `0` |
| `step_retry` | `int` | `0` |
| `outcome` | `str \| None` | `None` |
| `message` | `str \| None` | `None` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |
| `input_units` | `dict[str, str]` | `{}` |
| `output_units` | `dict[str, str]` | `{}` |
| `output_pins` | `dict[str, str]` | `{}` |
| `input_source_methods` | `dict[str, str]` | `{}` |
| `output_source_methods` | `dict[str, str]` | `{}` |
| `step_target` | `str \| None` | `None` |

### `test.measurement` — `MeasurementRecorded`

A single measurement. Normalized: carries only measurement-specific fields.

| Field | Type | Default |
|---|---|---|
| `step_name` | `str` | *required* |
| `step_index` | `int` | *required* |
| `step_path` | `str` | `''` |
| `vector_index` | `int \| None` | `None` |
| `vector_outer_index` | `int \| None` | `None` |
| `step_retry` | `int` | `0` |
| `retry` | `int` | `0` |
| `measurement_name` | `str` | *required* |
| `measurement_timestamp` | `datetime \| None` | `None` |
| `value` | `float \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `outcome` | `str \| None` | `None` |
| `limit_low` | `float \| None` | `None` |
| `limit_high` | `float \| None` | `None` |
| `limit_nominal` | `float \| None` | `None` |
| `limit_comparator` | `str \| None` | `None` |
| `characteristic` | `str \| None` | `None` |
| `spec_ref` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `fixture_connection` | `str \| None` | `None` |
| `instrument_role` | `str \| None` | `None` |
| `instrument_channel` | `str \| None` | `None` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |

### `test.observation` — `Observation`

Emitted by ``Context.observe(key, value)``.

| Field | Type | Default |
|---|---|---|
| `step_name` | `str` | `''` |
| `step_index` | `int` | `0` |
| `step_path` | `str` | `''` |
| `vector_index` | `int \| None` | `None` |
| `retry` | `int` | `0` |
| `name` | `str` | *required* |
| `value` | `Any` | `None` |
| `unit` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `source_method` | `str \| None` | `None` |
| `level` | `Literal['run'] \| None` | `None` |

### `test.steps_discovered` — `StepsDiscovered`

Emitted after instruments connect, before steps execute.

| Field | Type | Default |
|---|---|---|
| `items` | `list[dict[str, JsonValue]]` | `[]` |

## Route (switching) events

### `route.closed` — `RouteClosed`

Emitted when switch channels are closed to activate a route.

| Field | Type | Default |
|---|---|---|
| `connection_name` | `str` | *required* |
| `switch_role` | `str` | *required* |
| `channels` | `list[str]` | *required* |

### `route.opened` — `RouteOpened`

Emitted when switch channels are opened to deactivate a route.

| Field | Type | Default |
|---|---|---|
| `connection_name` | `str` | *required* |
| `switch_role` | `str` | *required* |
| `channels` | `list[str]` | *required* |

## Instrument (proxy traffic) events

### `instrument.set` — `InstrumentSet`

Emitted when a driver set method is called via proxy.

| Field | Type | Default |
|---|---|---|
| `instrument_role` | `str` | *required* |
| `channel_id` | `str` | *required* |
| `attribute` | `str` | *required* |
| `value` | `Any` | `None` |
| `unit` | `str \| None` | `None` |
| `resource_name` | `str` | `''` |

### `instrument.configure` — `InstrumentConfigure`

Emitted when a driver configure method is called via proxy.

| Field | Type | Default |
|---|---|---|
| `instrument_role` | `str` | *required* |
| `method` | `str` | *required* |
| `parameters` | `dict[str, Any]` | `{}` |
| `resource_name` | `str` | `''` |

## Instrument (reservation) events

### `instrument.reserved` — `InstrumentReserved`

Emitted by the pool when an exclusive instrument reservation is acquired.

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `resource_name` | `str` | *required* |
| `waited_ms` | `float` | *required* |
| `step_index` | `int \| None` | `None` |
| `step_retry` | `int \| None` | `None` |

### `instrument.released` — `InstrumentReleased`

Emitted by the pool when an instrument reservation is released.

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `resource_name` | `str` | *required* |
| `step_index` | `int \| None` | `None` |
| `step_retry` | `int \| None` | `None` |

## Channel (lifecycle) events

### `channel.started` — `ChannelStarted`

A stream received its first sample in this session.

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `unit` | `str \| None` | `None` |
| `instrument_role` | `str \| None` | `None` |
| `source_method` | `str \| None` | `None` |
| `instrument_resource_name` | `str \| None` | `None` |
| `instrument_channel` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `site` | `str \| None` | `None` |

### `channel.ended` — `ChannelEnded`

A channel was sealed for this session.

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `site` | `str \| None` | `None` |
| `reason` | `str` | *required* |

### `channel.checkpoint` — `ChannelCheckpoint`

Low-rate liveness + progress marker from an active channel producer.

| Field | Type | Default |
|---|---|---|
| `uri` | `str` | *required* |
| `sample_offset` | `int` | `0` |

## Diagnostic events

### `diagnostic.warning` — `DiagnosticWarning`

| Field | Type | Default |
|---|---|---|
| `source` | `str` | `''` |
| `message` | `str` | `''` |
| `details` | `dict[str, Any]` | `{}` |

### `diagnostic.error` — `DiagnosticError`

| Field | Type | Default |
|---|---|---|
| `source` | `str` | `''` |
| `message` | `str` | `''` |
| `details` | `dict[str, Any]` | `{}` |

## File events

### `file.started` — `FileStarted`

Emitted when a FileStore streaming sink opens.

| Field | Type | Default |
|---|---|---|
| `file_id` | `UUID` | *required* |
| `name` | `str` | `''` |
| `format` | `str` | `''` |

### `file.ended` — `FileEnded`

Emitted when a FileStore streaming sink closes.

| Field | Type | Default |
|---|---|---|
| `file_id` | `UUID` | *required* |
| `uri` | `str \| None` | `None` |
| `size_bytes` | `int \| None` | `None` |

### `file.checkpoint` — `FileCheckpoint`

Low-rate liveness + progress marker from an active file sink.

| Field | Type | Default |
|---|---|---|
| `uri` | `str` | *required* |
| `byte_offset` | `int` | `0` |

## Dialog events

### `dialog.opened` — `DialogOpened`

Emitted when an operator dialog is shown, pausing test execution.

| Field | Type | Default |
|---|---|---|
| `dialog_id` | `UUID` | *required* |
| `dialog_type` | `str` | *required* |
| `title` | `str` | *required* |
| `message` | `str` | *required* |
| `step_name` | `str \| None` | `None` |
| `blocking` | `bool` | `True` |
| `choices` | `list[str] \| None` | `None` |
| `input_type` | `str \| None` | `None` |
| `agent_answers_allowed` | `bool \| None` | `None` |
| `suggestions` | `list[str] \| None` | `None` |

### `dialog.answer_offered` — `DialogAnswerOffered`

Emitted by any process that answers an open dialog. The asking run is the sole judge: it takes the first valid offer and records ``DialogResponded``; an offer it does not take stays in the log as an unmatched offer.

| Field | Type | Default |
|---|---|---|
| `dialog_id` | `UUID` | *required* |
| `answer` | `DialogAnswer` | *required* |
| `answered_by` | `Literal['operator', 'agent']` | `'operator'` |

### `dialog.responded` — `DialogResponded`

Emitted when an operator dialog receives a response.

| Field | Type | Default |
|---|---|---|
| `dialog_id` | `UUID` | *required* |
| `dialog_type` | `str` | *required* |
| `response_type` | `str` | *required* |
| `duration_seconds` | `float` | *required* |
| `value` | `str \| None` | `None` |
| `choice` | `int \| None` | `None` |
<!-- GENERATED:event-types-by-category:end -->

## Discriminated union

Every event class above is folded into the `Event` discriminated union for deserialization:

```python
from testerkit.data.events import Event

event = Event.model_validate(json_payload)   # picks the right subclass by event_type
```

`ALL_EVENTS` (a set of every class) and the per-category sets (`SESSION_EVENTS`, `RUN_EVENTS`, `SITE_EVENTS`, `FIXTURE_EVENTS`, `TEST_EVENTS`, `ROUTE_EVENTS`, `INSTRUMENT_EVENTS`, `DIAGNOSTIC_EVENTS`, `FILE_EVENTS`, `DIALOG_EVENTS`) are also exported from `testerkit.data.events` for subscribers that filter by category.

## See also

- [Event log concept](../../concepts/data/event-log.md) — why event sourcing, and how the log is consumed
- [Data stores](../../concepts/data/data-stores.md) — where events, runs, channels, and files each live
- [Querying events](../../how-to/data/querying-events.md) — DuckDB / Python recipes
- [Parquet schema](parquet-schema.md) — the materialized row shape derived from these events
