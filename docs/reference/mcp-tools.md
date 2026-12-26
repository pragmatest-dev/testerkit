# MCP tools

Every tool and prompt of the MCP server.

<!-- GENERATED:mcp-tools:start -->
## Project

See [MCP server](../ai-agents/mcp-server.md).

### `testerkit_open`

Get URL to view an entity in the browser UI.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="base_url"></a>`base_url` | string | `http://localhost:8000` |  |  |
| <a id="id"></a>`id` | string | required |  |  |
| <a id="type"></a>`type` | string | required |  |  |

### `testerkit_project`

Unified TesterKit operations: init, list, get, save, read, new, validate.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="action"></a>`action` | string | required |  |  |
| <a id="content"></a>`content` | object |  |  |  |
| <a id="create"></a>`create` | boolean | `true` |  |  |
| <a id="testerkit_project-id"></a>`id` | string |  |  |  |
| <a id="include_incomplete"></a>`include_incomplete` | boolean | `false` |  |  |
| <a id="path"></a>`path` | string |  |  |  |
| <a id="preview"></a>`preview` | boolean | `false` |  |  |
| <a id="project"></a>`project` | string |  |  |  |
| <a id="scaffold"></a>`scaffold` | boolean | `true` |  |  |
| <a id="sequence"></a>`sequence` | string |  |  |  |
| <a id="template"></a>`template` | string |  |  |  |
| <a id="test_phase"></a>`test_phase` | string |  |  |  |
| <a id="testerkit_project-type"></a>`type` | string |  |  |  |
| <a id="version"></a>`version` | string |  |  |  |

### `testerkit_schema`

Get JSON Schema for a TesterKit YAML file type.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="yaml_type"></a>`yaml_type` | string |  |  |  |

### `datasheet-to-test` (prompt)

Get the full datasheet-to-test workflow guide.

## Discovery and matching

See [Matching](../stations/matching.md).

### `testerkit_discover`

Scan for connected instruments across all protocols.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="protocols"></a>`protocols` | list of string |  |  |  |

### `testerkit_match`

Check compatibility between parts, stations, and fixtures.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="fixture_definition"></a>`fixture_definition` | string |  |  |  |
| <a id="part_definition"></a>`part_definition` | string |  |  |  |
| <a id="testerkit_match-project"></a>`project` | string |  |  |  |
| <a id="requirements"></a>`requirements` | list of object |  |  |  |
| <a id="station_definition"></a>`station_definition` | string |  |  |  |

## Runs and prompts

See [Agent runs](../ai-agents/agent-runs.md).

### `testerkit_dialogs`

The operator questions waiting in the project: read them, answer them.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_dialogs-action"></a>`action` | string | required | `list`, `get`, `respond` |  |
| <a id="answered_by"></a>`answered_by` | string | `operator` | `operator`, `agent` |  |
| <a id="cancelled"></a>`cancelled` | boolean | `false` |  |  |
| <a id="choice"></a>`choice` | integer |  |  |  |
| <a id="confirmed"></a>`confirmed` | boolean | `false` |  |  |
| <a id="dialog_id"></a>`dialog_id` | string |  |  |  |
| <a id="testerkit_dialogs-project"></a>`project` | string |  |  |  |
| <a id="run_id"></a>`run_id` | string |  |  |  |
| <a id="session_id"></a>`session_id` | string |  |  |  |
| <a id="value"></a>`value` | string |  |  |  |

### `testerkit_run`

Start a run and return at once with `{run_id, status}`.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="auto_confirm"></a>`auto_confirm` | boolean | `false` |  |  |
| <a id="testerkit_run-fixture_definition"></a>`fixture_definition` | string |  |  |  |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | string |  |  |  |
| <a id="inline_profile"></a>`inline_profile` | object |  |  |  |
| <a id="inline_sequence"></a>`inline_sequence` | object |  |  |  |
| <a id="inputs"></a>`inputs` | object |  |  |  |
| <a id="keyword"></a>`keyword` | string |  |  |  |
| <a id="mock_instruments"></a>`mock_instruments` | boolean |  |  |  |
| <a id="no_sequence"></a>`no_sequence` | boolean | `false` |  |  |
| <a id="no_test_profile"></a>`no_test_profile` | boolean | `false` |  |  |
| <a id="operator_id"></a>`operator_id` | string |  |  |  |
| <a id="testerkit_run-project"></a>`project` | string | required |  |  |
| <a id="rehearse"></a>`rehearse` | boolean | `false` |  |  |
| <a id="testerkit_run-sequence"></a>`sequence` | string |  |  |  |
| <a id="site"></a>`site` | string |  |  |  |
| <a id="testerkit_run-station_definition"></a>`station_definition` | string |  |  |  |
| <a id="station_serial_number"></a>`station_serial_number` | string |  |  |  |
| <a id="test_path"></a>`test_path` | string or list of string |  |  |  |
| <a id="testerkit_run-test_phase"></a>`test_phase` | string |  |  |  |
| <a id="test_profile"></a>`test_profile` | string |  |  |  |
| <a id="uut_lot_number"></a>`uut_lot_number` | string |  |  |  |
| <a id="uut_part_number"></a>`uut_part_number` | string |  |  |  |
| <a id="uut_revision"></a>`uut_revision` | string |  |  |  |
| <a id="uut_serial_number"></a>`uut_serial_number` | string |  |  |  |
| <a id="uut_serial_numbers"></a>`uut_serial_numbers` | object |  |  |  |

### `testerkit_run_status`

Status of any run in the project, however it was started (this server, `testerkit serve`, a terminal, CI), read from the event log: `status` (pending, running or ended, derived from the rest), `outcome` (passed, failed, skipped, errored, terminated, aborted or done; empty while the run is going), `message` (why a run that could not finish ended), `started_at`, `ended_at`, `progress_pct`, `current_step`, `sequence_id` (the sequence the run follows, also when a profile or the project's `default_sequence` chose it; empty for a plain run).

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_run_status-project"></a>`project` | string |  |  |  |
| <a id="testerkit_run_status-run_id"></a>`run_id` | string | required |  |  |

## Data

See [Ask an agent about results](../ai-agents/ask-about-results.md).

### `testerkit_channels`

Query channel data from the streaming channel store.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="channel_id"></a>`channel_id` | string | required |  |  |
| <a id="instrument_channel"></a>`instrument_channel` | string |  |  |  |
| <a id="instrument_role"></a>`instrument_role` | string |  |  |  |
| <a id="kind"></a>`kind` | string |  |  |  |
| <a id="last_n"></a>`last_n` | integer |  |  |  |
| <a id="max_points"></a>`max_points` | integer |  |  |  |
| <a id="testerkit_channels-project"></a>`project` | string |  |  |  |
| <a id="testerkit_channels-session_id"></a>`session_id` | string |  |  |  |
| <a id="testerkit_channels-site"></a>`site` | string |  |  |  |
| <a id="uut_pin"></a>`uut_pin` | string |  |  |  |

### `testerkit_events`

Query events from the event store.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="event_type"></a>`event_type` | string |  |  |  |
| <a id="limit"></a>`limit` | integer | `100` |  |  |
| <a id="testerkit_events-project"></a>`project` | string |  |  |  |
| <a id="role"></a>`role` | string |  |  |  |
| <a id="testerkit_events-session_id"></a>`session_id` | string |  |  |  |
| <a id="since"></a>`since` | string |  |  |  |

### `testerkit_files`

List FileStore artifacts (blobs, waveforms, streaming captures).

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_files-limit"></a>`limit` | integer | `50` |  |  |
| <a id="testerkit_files-project"></a>`project` | string |  |  |  |
| <a id="testerkit_files-run_id"></a>`run_id` | string |  |  |  |
| <a id="testerkit_files-session_id"></a>`session_id` | string |  |  |  |
| <a id="uri"></a>`uri` | string |  |  |  |

### `testerkit_history`

The evidence for why a reading failed.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="measurement_name"></a>`measurement_name` | string |  |  |  |
| <a id="testerkit_history-project"></a>`project` | string |  |  |  |
| <a id="testerkit_history-run_id"></a>`run_id` | string | required |  |  |

### `testerkit_runs`

Query the runs table — denormalized run-level summaries.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_runs-action"></a>`action` | string | `list` |  |  |
| <a id="testerkit_runs-limit"></a>`limit` | integer | `50` |  |  |
| <a id="outcome"></a>`outcome` | object |  |  |  |
| <a id="testerkit_runs-project"></a>`project` | string |  |  |  |
| <a id="testerkit_runs-run_id"></a>`run_id` | string |  |  |  |
| <a id="testerkit_runs-station_definition"></a>`station_definition` | string |  |  |  |
| <a id="station_hostname"></a>`station_hostname` | string |  |  |  |
| <a id="testerkit_runs-test_phase"></a>`test_phase` | string |  |  |  |
| <a id="testerkit_runs-uut_lot_number"></a>`uut_lot_number` | string |  |  |  |
| <a id="testerkit_runs-uut_part_number"></a>`uut_part_number` | string |  |  |  |
| <a id="testerkit_runs-uut_serial_number"></a>`uut_serial_number` | string |  |  |  |

### `testerkit_sessions`

List known sessions with metadata.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_sessions-project"></a>`project` | string |  |  |  |

### `testerkit_steps`

Query the steps table for one run.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_steps-action"></a>`action` | string | `list` |  |  |
| <a id="testerkit_steps-include_incomplete"></a>`include_incomplete` | boolean | `false` |  |  |
| <a id="testerkit_steps-project"></a>`project` | string |  |  |  |
| <a id="testerkit_steps-run_id"></a>`run_id` | string | required |  |  |

## Metrics

See [Metrics](../analysis/metrics.md).

### `testerkit_metrics`

Query manufacturing-test analytics.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_metrics-action"></a>`action` | string | required |  |  |
| <a id="min_samples"></a>`min_samples` | integer | `10` |  |  |
| <a id="period"></a>`period` | string | `day` | `day`, `week`, `month` |  |
| <a id="profile_id"></a>`profile_id` | string |  |  |  |
| <a id="testerkit_metrics-project"></a>`project` | string |  |  |  |
| <a id="testerkit_metrics-since"></a>`since` | string |  |  |  |
| <a id="testerkit_metrics-station_hostname"></a>`station_hostname` | string |  |  |  |
| <a id="testerkit_metrics-test_phase"></a>`test_phase` | string |  |  |  |
| <a id="top_n"></a>`top_n` | integer | `10` |  |  |
| <a id="until"></a>`until` | string |  |  |  |
| <a id="testerkit_metrics-uut_lot_number"></a>`uut_lot_number` | string |  |  |  |
| <a id="testerkit_metrics-uut_part_number"></a>`uut_part_number` | string |  |  |  |

## Measurement history

See [Comparable results](../analysis/comparable-results.md).

### `testerkit_input_set_cells`

Cells of one measurement over a window of station days (each station's local calendar date; `since` and `until` are those dates, passed through unconverted).

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | string |  |  |  |
| <a id="include_retried"></a>`include_retried` | boolean | `false` |  |  |
| <a id="input_set_codes"></a>`input_set_codes` | list of string |  |  |  |
| <a id="testerkit_input_set_cells-measurement_name"></a>`measurement_name` | string | required |  |  |
| <a id="testerkit_input_set_cells-project"></a>`project` | string |  |  |  |
| <a id="sequence_id"></a>`sequence_id` | string |  |  |  |
| <a id="testerkit_input_set_cells-since"></a>`since` | string | required |  |  |
| <a id="testerkit_input_set_cells-station_hostname"></a>`station_hostname` | string |  |  |  |
| <a id="step_path"></a>`step_path` | string | required |  |  |
| <a id="testerkit_input_set_cells-test_phase"></a>`test_phase` | list of string |  |  |  |
| <a id="testerkit_input_set_cells-until"></a>`until` | string |  |  |  |
| <a id="testerkit_input_set_cells-uut_part_number"></a>`uut_part_number` | string |  |  |  |
| <a id="testerkit_input_set_cells-uut_pin"></a>`uut_pin` | string |  |  |  |

### `testerkit_input_set_days`

The cells of `testerkit_input_set_cells` one station day at a time, oldest first.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_input_set_days-characteristic"></a>`characteristic` | string |  |  |  |
| <a id="testerkit_input_set_days-include_retried"></a>`include_retried` | boolean | `false` |  |  |
| <a id="testerkit_input_set_days-input_set_codes"></a>`input_set_codes` | list of string |  |  |  |
| <a id="testerkit_input_set_days-measurement_name"></a>`measurement_name` | string | required |  |  |
| <a id="testerkit_input_set_days-project"></a>`project` | string |  |  |  |
| <a id="testerkit_input_set_days-sequence_id"></a>`sequence_id` | string |  |  |  |
| <a id="testerkit_input_set_days-since"></a>`since` | string | required |  |  |
| <a id="testerkit_input_set_days-station_hostname"></a>`station_hostname` | string |  |  |  |
| <a id="testerkit_input_set_days-step_path"></a>`step_path` | string | required |  |  |
| <a id="testerkit_input_set_days-test_phase"></a>`test_phase` | list of string |  |  |  |
| <a id="testerkit_input_set_days-until"></a>`until` | string |  |  |  |
| <a id="testerkit_input_set_days-uut_part_number"></a>`uut_part_number` | string |  |  |  |
| <a id="testerkit_input_set_days-uut_pin"></a>`uut_pin` | string |  |  |  |

### `testerkit_input_set_values`

Raw measurement rows of one cell, from a `testerkit_input_set_cells` row.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="cell"></a>`cell` | object |  |  |  |
| <a id="testerkit_input_set_values-characteristic"></a>`characteristic` | string |  |  |  |
| <a id="day"></a>`day` | string |  |  |  |
| <a id="include"></a>`include` | list of object |  |  |  |
| <a id="testerkit_input_set_values-include_retried"></a>`include_retried` | boolean | `false` |  |  |
| <a id="input_set_code"></a>`input_set_code` | string | required |  |  |
| <a id="limit_comparator"></a>`limit_comparator` | string |  |  |  |
| <a id="limit_high"></a>`limit_high` | number |  |  |  |
| <a id="limit_low"></a>`limit_low` | number |  |  |  |
| <a id="testerkit_input_set_values-measurement_name"></a>`measurement_name` | string | required |  |  |
| <a id="testerkit_input_set_values-outcome"></a>`outcome` | string |  |  |  |
| <a id="testerkit_input_set_values-project"></a>`project` | string |  |  |  |
| <a id="testerkit_input_set_values-sequence_id"></a>`sequence_id` | string |  |  |  |
| <a id="testerkit_input_set_values-since"></a>`since` | string | required |  |  |
| <a id="testerkit_input_set_values-station_hostname"></a>`station_hostname` | string |  |  |  |
| <a id="testerkit_input_set_values-step_path"></a>`step_path` | string | required |  |  |
| <a id="testerkit_input_set_values-test_phase"></a>`test_phase` | list of string |  |  |  |
| <a id="testerkit_input_set_values-until"></a>`until` | string |  |  |  |
| <a id="testerkit_input_set_values-uut_part_number"></a>`uut_part_number` | string |  |  |  |
| <a id="testerkit_input_set_values-uut_pin"></a>`uut_pin` | string |  |  |  |

### `testerkit_input_sets`

The input sets seen on one measurement.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_input_sets-characteristic"></a>`characteristic` | string |  |  |  |
| <a id="testerkit_input_sets-measurement_name"></a>`measurement_name` | string | required |  |  |
| <a id="testerkit_input_sets-project"></a>`project` | string |  |  |  |
| <a id="testerkit_input_sets-step_path"></a>`step_path` | string | required |  |  |
| <a id="testerkit_input_sets-uut_pin"></a>`uut_pin` | string |  |  |  |

### `testerkit_measurement_identities`

The measurement identities (step, name, characteristic ID, pin) seen on each part and station, narrowed to `uut_part_number` and `station_hostname` when given.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_measurement_identities-project"></a>`project` | string |  |  |  |
| <a id="testerkit_measurement_identities-station_hostname"></a>`station_hostname` | string |  |  |  |
| <a id="testerkit_measurement_identities-uut_part_number"></a>`uut_part_number` | string |  |  |  |

### `testerkit_station_day_label`

The label for the station days of the runs of `uut_part_number` and `station_hostname`.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_station_day_label-project"></a>`project` | string |  |  |  |
| <a id="testerkit_station_day_label-since"></a>`since` | string |  |  |  |
| <a id="testerkit_station_day_label-station_hostname"></a>`station_hostname` | string or list of string |  |  |  |
| <a id="testerkit_station_day_label-until"></a>`until` | string |  |  |  |
| <a id="testerkit_station_day_label-uut_part_number"></a>`uut_part_number` | string or list of string |  |  |  |
<!-- GENERATED:mcp-tools:end -->
