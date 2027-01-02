# MCP tools

Every tool and prompt of the MCP server.

<!-- GENERATED:mcp-tools:start -->
While an [index is built](../data/manage-data.md#index-rebuild), a tool that reads it waits up to 10 seconds, then answers with an error that has `files_read` and `files_total`.

## Project

See [MCP server](../ai-agents/mcp-server.md).

### `testerkit_open`

Get URL to view an entity in the browser UI.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="base_url"></a>`base_url` | string |  |  | Address of the operator interface; left out, the running `testerkit serve` of this project, or `http://localhost:8000` when none runs; over HTTP, the address of the request. |
| <a id="id"></a>`id` | string | required |  | Id of the run, or the name of the file without `.yaml`. |
| <a id="project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="type"></a>`type` | string | required | `part`, `station`, `run`, `fixture` | What to open. |

### `testerkit_project`

Unified TesterKit operations: init, list, get, save, read, new, validate.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="action"></a>`action` | string | required | `init`, `list`, `get`, `save`, `read`, `new`, `validate`, `lookup_enum`, `enum_reference` | What to do with the project or a file in it. |
| <a id="content"></a>`content` | object |  |  | For `save`: the keys to change with their new values. |
| <a id="create"></a>`create` | boolean | `true` |  | For `init`: `true` creates the folder when it is missing. |
| <a id="testerkit_project-id"></a>`id` | string |  |  | Name of the file without `.yaml`, id of the run, or the abbreviation for `lookup_enum`. |
| <a id="include_incomplete"></a>`include_incomplete` | boolean | `false` |  | For `get` of `run`: also gives the steps that are running or have not started. |
| <a id="path"></a>`path` | string |  |  | Folder for `init`; file for `read`, or `template:<name>` or `docs:<page>`; file or folder for `validate`, which checks the whole project when it is left out. |
| <a id="preview"></a>`preview` | boolean | `false` |  | For `save`: `true` returns the difference and writes nothing. |
| <a id="testerkit_project-project"></a>`project` | string |  |  | Folder of the project, as `init` returned it; required for all actions but `init`, `lookup_enum` and `enum_reference`. |
| <a id="scaffold"></a>`scaffold` | boolean | `true` |  | For `init`: `true` creates the subfolders of a project. |
| <a id="sequence"></a>`sequence` | string |  |  | For `list` of `profile`: only profiles for this sequence. |
| <a id="template"></a>`template` | string |  |  | For `new`: the shipped definition to copy, such as `generic_dmm`. |
| <a id="test_phase"></a>`test_phase` | string |  |  | For `list` of `profile`: only profiles of this phase. |
| <a id="testerkit_project-type"></a>`type` | string |  | `station`, `part`, `sequence`, `fixture`, `instrument`, `asset`, `profile`, `run`, `test` | Kind of file or entry; a `run` can't be saved, and a `test` can only be saved. |
| <a id="version"></a>`version` | string |  |  | For `save` over an existing file: the version that `get` returned. |

### `testerkit_schema`

Get JSON Schema for a TesterKit YAML file type.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="yaml_type"></a>`yaml_type` | string |  | `instrument`, `part`, `station`, `fixture`, `asset`, `project`, `profile`, `sequence` | Kind of file; left out, the kinds are listed. |

### `datasheet-to-test` (prompt)

Get the full datasheet-to-test workflow guide.

## Discovery and matching

See [Matching](../stations/matching.md).

### `testerkit_discover`

Scan for connected instruments across all protocols.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="protocols"></a>`protocols` | list of string |  |  | Kinds of connection to search, such as `visa`, `ni` or `serial`; left out, all of them. |

### `testerkit_match`

Check compatibility between parts, stations, and fixtures.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="fixture_definition"></a>`fixture_definition` | string |  |  | Fixture to find fitting stations for: its file name in `fixtures/` without `.yaml`. |
| <a id="part_definition"></a>`part_definition` | string |  |  | Part to check: its file name in `parts/` without `.yaml`. |
| <a id="testerkit_match-project"></a>`project` | string |  |  | Folder of the project; required with `fixture_definition` or `requirements`. |
| <a id="requirements"></a>`requirements` | list of object |  |  | What instruments must be able to do, to get fitting ones from the catalog. |
| <a id="station_definition"></a>`station_definition` | string |  |  | Check only this station, in detail: its file name in `stations/` without `.yaml`. |

## Runs and prompts

See [Agent runs](../ai-agents/agent-runs.md).

### `testerkit_prompts`

The operator prompts waiting in the project: read them, answer them.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_prompts-action"></a>`action` | string | required | `list`, `get`, `answer` | What to do: `list` the open prompts, `get` one or `answer` one. |
| <a id="answered_by"></a>`answered_by` | string |  |  | Required for `answer`: `agent_relayed` when you pass on an answer that the user named or said yes to, `agent` when you chose it or worked it out yourself. |
| <a id="choice"></a>`choice` | integer |  |  | Position of the chosen answer in `choices`, counted from 0. |
| <a id="confirmed"></a>`confirmed` | boolean | `false` |  | `true` to continue, for a confirm prompt. |
| <a id="testerkit_prompts-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="prompt_id"></a>`prompt_id` | string |  |  | Id of the prompt; required for `get` and `answer`. |
| <a id="run_id"></a>`run_id` | string |  |  | Only prompts of this run, by its full id. |
| <a id="session_id"></a>`session_id` | string |  |  | Only prompts of this session, by its full id. |
| <a id="stopped"></a>`stopped` | boolean | `false` |  | `true` stops the run. |
| <a id="value"></a>`value` | string |  |  | Text or number that was entered. |

### `testerkit_run`

Start a run and return at once with `{run_id, status}`.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_run-fixture_definition"></a>`fixture_definition` | string |  |  | Fixture that the run uses: its file name in `fixtures/` without `.yaml`. |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | string |  |  | Serial number of the fixture. |
| <a id="inline_profile"></a>`inline_profile` | object |  |  | Whole profile given here in place of a file, with the keys of `profiles/<name>.yaml`. |
| <a id="inline_sequence"></a>`inline_sequence` | object |  |  | Whole sequence given here in place of a file, with the keys of `sequences/<id>.yaml` without an id. |
| <a id="inputs"></a>`inputs` | object |  |  | Answers to the project's `required_inputs`, by name, as text or a number; these are not asked. |
| <a id="keyword"></a>`keyword` | string |  |  | Only tests whose name fits this `pytest` expression, as with the option `-k`. |
| <a id="mock_instruments"></a>`mock_instruments` | boolean |  |  | `true` runs with mocks in place of the instruments, `false` with real ones; left out, the profile or the project decides. |
| <a id="no_sequence"></a>`no_sequence` | boolean | `false` |  | `true` runs without a sequence, for example to run a test that the project's `default_sequence` doesn't list. |
| <a id="no_test_profile"></a>`no_test_profile` | boolean | `false` |  | `true` runs without a profile, also when the project has a `default_profile`. |
| <a id="operator_id"></a>`operator_id` | string |  |  | Who runs the test, such as a login name or badge number. |
| <a id="testerkit_run-project"></a>`project` | string | required |  | Folder of the project, as `testerkit_project(action="init")` returned it. |
| <a id="rehearse"></a>`rehearse` | boolean | `false` |  | `true` asks for all that the phase asks for, and saves the run as a rehearsal, which does not count. |
| <a id="relayed"></a>`relayed` | list of string |  |  | Required when you send `inputs`, `uut_serial_number`, `uut_serial_numbers` or `uut_part_number`: the names of those that the user named or said yes to. |
| <a id="testerkit_run-sequence"></a>`sequence` | string |  |  | Sequence that runs: its file name in `sequences/` without `.yaml`; left out, the project's `default_sequence`. |
| <a id="site"></a>`site` | string |  |  | Only this site, by its number from 0 or its name. |
| <a id="testerkit_run-station_definition"></a>`station_definition` | string |  |  | Station that the run uses: its file name in `stations/` without `.yaml`. |
| <a id="station_serial_number"></a>`station_serial_number` | string |  |  | Serial number of the station, in place of its file name. |
| <a id="test_path"></a>`test_path` | string or list of string |  |  | What runs: a folder, a file or a test such as `tests/test_rail.py::test_rail`, or a list of them. |
| <a id="testerkit_run-test_phase"></a>`test_phase` | string |  |  | Phase of the run, such as `production`. |
| <a id="test_profile"></a>`test_profile` | string |  |  | Profile that the run uses: its file name in `profiles/` without `.yaml`. |
| <a id="use_auto_answers"></a>`use_auto_answers` | boolean | `false` |  | `true` gives the auto answers, so nothing is asked; refused with real instruments, so use it with `mock_instruments=true`. |
| <a id="uut_lot_number"></a>`uut_lot_number` | string |  |  | Lot number of the unit. |
| <a id="uut_part_number"></a>`uut_part_number` | string |  |  | Part number of the unit. |
| <a id="uut_revision"></a>`uut_revision` | string |  |  | Revision of the unit. |
| <a id="uut_serial_number"></a>`uut_serial_number` | string |  |  | Serial number of the unit. |
| <a id="uut_serial_numbers"></a>`uut_serial_numbers` | object |  |  | Serial numbers of the units in a run with several sites, by the name of the site. |

### `testerkit_run_status`

Status of any run in the project, however it was started (this server, `testerkit serve`, a terminal, CI), read from the event log: `status` (pending, running or ended, derived from the rest), `outcome` (passed, failed, skipped, errored, terminated, aborted or done; empty while the run is going), `message` (why a run that could not finish ended), `started_at`, `ended_at`, `progress_pct`, `current_step`, `sequence_id` (the sequence the run follows, also when a profile or the project's `default_sequence` chose it; empty for a plain run).

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_run_status-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_run_status-run_id"></a>`run_id` | string | required |  | The run's id, or a start of it that only one run has. |

## Data

See [Ask an agent about results](../ai-agents/ask-about-results.md).

### `testerkit_channels`

Query channel data from the streaming channel store.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="channel_id"></a>`channel_id` | string | required |  | Name of the channel, such as `scope.ch1_waveform`. |
| <a id="instrument_channel"></a>`instrument_channel` | string |  |  | Only samples from this channel of the instrument. |
| <a id="instrument_role"></a>`instrument_role` | string |  |  | Only samples that the instrument with this role read. |
| <a id="kind"></a>`kind` | string |  | `number`, `bool`, `text`, `list`, `dict` | Only samples of one kind of value. |
| <a id="last_n"></a>`last_n` | integer |  |  | Only the newest samples, at most this many. |
| <a id="max_points"></a>`max_points` | integer |  |  | Reduce the answer to at most this many samples that keep the shape of the curve. |
| <a id="testerkit_channels-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_channels-session_id"></a>`session_id` | string |  |  | Only samples of this session. |
| <a id="site_index"></a>`site_index` | integer or string |  |  | Only samples of the site with this number in a run with several sites (the first is 0); an empty text selects samples from outside one. |
| <a id="uut_pin"></a>`uut_pin` | string |  |  | Only samples read at this pin of the unit; an empty text selects samples without a pin. |
| <a id="writer_key"></a>`writer_key` | string |  |  | Only samples of one writer (one producing process): the first 8 characters of the writer id stored in the file, as in each sample's `writer_key`; an empty text selects samples TesterKit 0.7 wrote. |

### `testerkit_events`

Query events from the event store.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="cursor"></a>`cursor` | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |
| <a id="event_type"></a>`event_type` | string |  | `channel.checkpointed`, `channel.ended`, `channel.started`, `file.checkpointed`, `file.ended`, `file.started`, `instrument.configured`, `instrument.connected`, `instrument.disconnected`, `instrument.identity_verified`, `instrument.released`, `instrument.reserved`, `instrument.set`, `measurement.recorded`, `output.recorded`, `prompt.answer_offered`, `prompt.answered`, `prompt.opened`, `route.closed`, `route.opened`, `run.ended`, `run.materialized`, `run.started`, `session.ended`, `session.started`, `site.ended`, `site.started`, `step.ended`, `step.started`, `steps.discovered`, `sync.arrived`, `sync.released`, `vector.ended`, `vector.started`, `warning.raised` | Only events of this type, such as `session.started`. |
| <a id="testerkit_events-instrument_role"></a>`instrument_role` | string |  |  | Only events of the instrument with this role. |
| <a id="limit"></a>`limit` | integer | `100` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="testerkit_events-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_events-session_id"></a>`session_id` | string |  |  | Only events of this session, by its full id. |
| <a id="since"></a>`since` | string |  |  | Only events after this time, as an ISO 8601 time. |
| <a id="until"></a>`until` | string |  |  | Only events up to this time, itself included, as an ISO 8601 time; a date includes that day. |

### `testerkit_files`

List FileStore artifacts (blobs, waveforms, streaming captures).

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_files-cursor"></a>`cursor` | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |
| <a id="testerkit_files-limit"></a>`limit` | integer | `50` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="testerkit_files-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_files-run_id"></a>`run_id` | string |  |  | Only files of this run. |
| <a id="testerkit_files-session_id"></a>`session_id` | string |  |  | Only files that this session saved. |
| <a id="uri"></a>`uri` | string |  |  | Only the file with this `file://` address. |

### `testerkit_history`

The evidence for why a reading failed.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="measurement_name"></a>`measurement_name` | string |  |  | Look at this measurement at every condition, passed or failed; left out, at every failed reading of the run. |
| <a id="testerkit_history-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_history-run_id"></a>`run_id` | string | required |  | The run's id, or a start of it that only one run has. |

### `testerkit_runs`

Query the runs table — denormalized run-level summaries, newest first.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_runs-action"></a>`action` | string | `list` | `list`, `get`, `refused` | What to do; `refused` lists the runs that could not be shown. |
| <a id="testerkit_runs-cursor"></a>`cursor` | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |
| <a id="git_remote"></a>`git_remote` | string |  |  | Only runs of the repository at this address; without `project_name`, only those that saved no project name, so runs of named projects are left out. |
| <a id="testerkit_runs-include_incomplete"></a>`include_incomplete` | boolean | `false` |  | Also gives the steps that are running or have not started. |
| <a id="testerkit_runs-instrument_role"></a>`instrument_role` | string |  |  | Only runs that recorded an instrument under this role, such as `dmm`. |
| <a id="instrument_serial_number"></a>`instrument_serial_number` | string |  |  | Only runs that recorded an instrument with this serial number; mocks are left out. |
| <a id="testerkit_runs-limit"></a>`limit` | integer | `50` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="outcome"></a>`outcome` | object |  |  | Only runs with this result: `passed`, `failed`, `errored`, `skipped`, `done`, `terminated` or `aborted`. |
| <a id="profile_id"></a>`profile_id` | string |  |  | Only runs with this test profile. |
| <a id="testerkit_runs-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="project_name"></a>`project_name` | string |  |  | Only runs of the project with this name, without regard to capitals: the `name` in its `testerkit.yaml`. |
| <a id="testerkit_runs-run_id"></a>`run_id` | string |  |  | For `get`: the run's id, or a start of it that only one run has. |
| <a id="sequence_id"></a>`sequence_id` | string |  |  | Only runs of this sequence. |
| <a id="testerkit_runs-since"></a>`since` | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="testerkit_runs-station_definition"></a>`station_definition` | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="station_hostname"></a>`station_hostname` | string |  |  | Only runs from the computer with this name. |
| <a id="testerkit_runs-test_phase"></a>`test_phase` | string |  |  | Only runs of this phase. |
| <a id="testerkit_runs-until"></a>`until` | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="testerkit_runs-uut_lot_number"></a>`uut_lot_number` | string |  |  | Only runs of this lot. |
| <a id="testerkit_runs-uut_part_number"></a>`uut_part_number` | string |  |  | Only runs of this part number. |
| <a id="testerkit_runs-uut_serial_number"></a>`uut_serial_number` | string |  |  | Only runs of the unit with this serial number. |

### `testerkit_sessions`

List known sessions with metadata.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_sessions-cursor"></a>`cursor` | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |
| <a id="testerkit_sessions-limit"></a>`limit` | integer | `100` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="testerkit_sessions-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |

### `testerkit_steps`

Query the steps table for one run.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_steps-action"></a>`action` | string | `list` | `list`, `tree` | `list` for the steps in order, `tree` for the steps below the ones they belong to. |
| <a id="testerkit_steps-include_incomplete"></a>`include_incomplete` | boolean | `false` |  | Also gives the steps that are running or have not started. |
| <a id="testerkit_steps-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_steps-run_id"></a>`run_id` | string | required |  | The run's id, or a start of it that only one run has. |

## Metrics

See [Metrics](../analysis/metrics.md).

### `testerkit_metrics`

Query manufacturing-test analytics.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_metrics-action"></a>`action` | string | required | `yield`, `pareto`, `ppk`, `trend`, `retest`, `time_loss` | What to compute. |
| <a id="min_samples"></a>`min_samples` | integer | `10` |  | How many readings a measurement must have to be listed. |
| <a id="period"></a>`period` | string | `day` | `day`, `week`, `month` | Length of time that one row of the answer covers. |
| <a id="testerkit_metrics-profile_id"></a>`profile_id` | string |  |  | Only runs with this test profile. |
| <a id="testerkit_metrics-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="readings"></a>`readings` | string | `first` | `first`, `last`, `all` | Which readings count when a unit was measured more than once: its `first` ever, its `last` or `all`. |
| <a id="testerkit_metrics-sequence_id"></a>`sequence_id` | string |  |  | Only runs of this sequence. |
| <a id="testerkit_metrics-since"></a>`since` | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="testerkit_metrics-station_definition"></a>`station_definition` | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="testerkit_metrics-station_hostname"></a>`station_hostname` | string |  |  | Only runs from the computer with this name. |
| <a id="testerkit_metrics-test_phase"></a>`test_phase` | string |  |  | Only runs of this phase, or `all` for every phase. |
| <a id="top_n"></a>`top_n` | integer | `10` |  | How many of the most frequent failures are listed. |
| <a id="testerkit_metrics-until"></a>`until` | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="testerkit_metrics-uut_lot_number"></a>`uut_lot_number` | string |  |  | Only runs of this lot. |
| <a id="testerkit_metrics-uut_part_number"></a>`uut_part_number` | string |  |  | Only runs of this part number. |

## Measurement history

See [Comparable results](../analysis/comparable-results.md).

### `testerkit_input_set_cells`

Cells of one measurement over a window of station days (each station's local calendar date; `since` and `until` are those dates, passed through unconverted).

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | string |  |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="include_retried"></a>`include_retried` | boolean | `false` |  | Also gives the attempts that a retry replaced. |
| <a id="input_set_codes"></a>`input_set_codes` | list of string |  |  | Only these input sets, by their `input_set_code` from `testerkit_input_sets`. |
| <a id="testerkit_input_set_cells-measurement_name"></a>`measurement_name` | string | required |  | Name of the measurement. |
| <a id="testerkit_input_set_cells-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_input_set_cells-sequence_id"></a>`sequence_id` | string |  |  | Only this sequence. |
| <a id="testerkit_input_set_cells-since"></a>`since` | string | required |  | First station day, `YYYY-MM-DD`: the calendar date at the station. |
| <a id="testerkit_input_set_cells-station_definition"></a>`station_definition` | string |  |  | Only this station definition, by its file name without `.yaml`. |
| <a id="testerkit_input_set_cells-station_hostname"></a>`station_hostname` | string |  |  | Only the computer with this name. |
| <a id="step_path"></a>`step_path` | string | required |  | Path of the step that has the measurement, such as `rail/check`. |
| <a id="step_target"></a>`step_target` | string |  |  | Only the test of this file and function, as a row's `step_target` names it; left out, every test of the step. |
| <a id="testerkit_input_set_cells-test_phase"></a>`test_phase` | list of string |  |  | Only these phases; left out or empty, every phase. |
| <a id="testerkit_input_set_cells-until"></a>`until` | string |  |  | Last station day, `YYYY-MM-DD`, itself included; left out, there is no end. |
| <a id="testerkit_input_set_cells-uut_part_number"></a>`uut_part_number` | string |  |  | Only this part number. |
| <a id="testerkit_input_set_cells-uut_pin"></a>`uut_pin` | string |  |  | Pin of the measurement; left out, only measurements without one. |

### `testerkit_input_set_days`

The cells of `testerkit_input_set_cells` one station day at a time, oldest first.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_input_set_days-characteristic"></a>`characteristic` | string |  |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="testerkit_input_set_days-include_retried"></a>`include_retried` | boolean | `false` |  | Also gives the attempts that a retry replaced. |
| <a id="testerkit_input_set_days-input_set_codes"></a>`input_set_codes` | list of string |  |  | Input sets to follow over the days, one to ten, by their `input_set_code` from `testerkit_input_sets`. |
| <a id="testerkit_input_set_days-measurement_name"></a>`measurement_name` | string | required |  | Name of the measurement. |
| <a id="testerkit_input_set_days-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_input_set_days-sequence_id"></a>`sequence_id` | string |  |  | Only this sequence. |
| <a id="testerkit_input_set_days-since"></a>`since` | string | required |  | First station day, `YYYY-MM-DD`: the calendar date at the station. |
| <a id="testerkit_input_set_days-station_definition"></a>`station_definition` | string |  |  | Only this station definition, by its file name without `.yaml`. |
| <a id="testerkit_input_set_days-station_hostname"></a>`station_hostname` | string |  |  | Only the computer with this name. |
| <a id="testerkit_input_set_days-step_path"></a>`step_path` | string | required |  | Path of the step that has the measurement, such as `rail/check`. |
| <a id="testerkit_input_set_days-step_target"></a>`step_target` | string |  |  | Only the test of this file and function, as a row's `step_target` names it; left out, every test of the step. |
| <a id="testerkit_input_set_days-test_phase"></a>`test_phase` | list of string |  |  | Only these phases; left out or empty, every phase. |
| <a id="testerkit_input_set_days-until"></a>`until` | string |  |  | Last station day, `YYYY-MM-DD`, itself included; left out, there is no end. |
| <a id="testerkit_input_set_days-uut_part_number"></a>`uut_part_number` | string |  |  | Only this part number. |
| <a id="testerkit_input_set_days-uut_pin"></a>`uut_pin` | string |  |  | Pin of the measurement; left out, only measurements without one. |

### `testerkit_input_set_values`

Raw measurement rows of one cell, from a `testerkit_input_set_cells` row.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="cell"></a>`cell` | object |  |  | One row of `testerkit_input_set_cells` exactly as returned, in place of the separate filters. |
| <a id="testerkit_input_set_values-characteristic"></a>`characteristic` | string |  |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="day"></a>`day` | string |  |  | Only this station day, `YYYY-MM-DD`. |
| <a id="include"></a>`include` | list of object |  |  | Inputs and outputs to add to each reading, as `{"role": "input" \| "output", "name": ...}` objects. |
| <a id="testerkit_input_set_values-include_retried"></a>`include_retried` | boolean | `false` |  | Also gives the attempts that a retry replaced. |
| <a id="input_set_code"></a>`input_set_code` | string | required |  | Input set whose readings are wanted, by its `input_set_code` from `testerkit_input_set_cells`. |
| <a id="limit_comparator"></a>`limit_comparator` | string |  | `EQ`, `NE`, `LT`, `LE`, `GT`, `GE`, `GELE`, `GELT`, `GTLE`, `GTLT` | Only readings that were judged with this comparator. |
| <a id="limit_high"></a>`limit_high` | number |  |  | Only readings that were judged with this upper limit. |
| <a id="limit_low"></a>`limit_low` | number |  |  | Only readings that were judged with this lower limit. |
| <a id="testerkit_input_set_values-measurement_name"></a>`measurement_name` | string | required |  | Name of the measurement. |
| <a id="measurement_outcome"></a>`measurement_outcome` | string |  | `passed`, `failed`, `skipped`, `errored`, `terminated`, `aborted`, `done` | Only readings with this result. |
| <a id="testerkit_input_set_values-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_input_set_values-sequence_id"></a>`sequence_id` | string |  |  | Only this sequence. |
| <a id="testerkit_input_set_values-since"></a>`since` | string | required |  | First station day, `YYYY-MM-DD`: the calendar date at the station. |
| <a id="testerkit_input_set_values-station_definition"></a>`station_definition` | string |  |  | Only this station definition, by its file name without `.yaml`. |
| <a id="testerkit_input_set_values-station_hostname"></a>`station_hostname` | string |  |  | Only the computer with this name. |
| <a id="testerkit_input_set_values-step_path"></a>`step_path` | string | required |  | Path of the step that has the measurement, such as `rail/check`. |
| <a id="testerkit_input_set_values-step_target"></a>`step_target` | string |  |  | Only the test of this file and function, as a row's `step_target` names it; left out, every test of the step. |
| <a id="testerkit_input_set_values-test_phase"></a>`test_phase` | list of string |  |  | Only these phases; left out or empty, every phase. |
| <a id="testerkit_input_set_values-until"></a>`until` | string |  |  | Last station day, `YYYY-MM-DD`, itself included; left out, there is no end. |
| <a id="testerkit_input_set_values-uut_part_number"></a>`uut_part_number` | string |  |  | Only this part number. |
| <a id="testerkit_input_set_values-uut_pin"></a>`uut_pin` | string |  |  | Pin of the measurement; left out, only measurements without one. |

### `testerkit_input_sets`

The input sets seen on one measurement.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_input_sets-characteristic"></a>`characteristic` | string |  |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="testerkit_input_sets-measurement_name"></a>`measurement_name` | string | required |  | Name of the measurement. |
| <a id="testerkit_input_sets-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_input_sets-step_path"></a>`step_path` | string | required |  | Path of the step that has the measurement, such as `rail/check`. |
| <a id="testerkit_input_sets-step_target"></a>`step_target` | string |  |  | Only the test of this file and function, as a row's `step_target` names it; left out, every test of the step. |
| <a id="testerkit_input_sets-uut_pin"></a>`uut_pin` | string |  |  | Pin of the measurement; left out, only measurements without one. |

### `testerkit_measurement_identities`

The measurement identities (step, name, characteristic ID, pin) seen on each part, hostname and station definition, narrowed to `uut_part_number`, `station_hostname` and `station_definition` when given.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_measurement_identities-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_measurement_identities-station_definition"></a>`station_definition` | string |  |  | Only measurements on this station definition, by its file name without `.yaml`. |
| <a id="testerkit_measurement_identities-station_hostname"></a>`station_hostname` | string |  |  | Only measurements from the computer with this name. |
| <a id="testerkit_measurement_identities-uut_part_number"></a>`uut_part_number` | string |  |  | Only measurements of this part number. |

### `testerkit_station_day_label`

The label for the station days of the runs of `uut_part_number`, `station_hostname` and `station_definition`.

| Parameter | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="testerkit_station_day_label-project"></a>`project` | string |  |  | Folder of the project; left out, the project of the working folder. |
| <a id="testerkit_station_day_label-since"></a>`since` | string |  |  | First station day, `YYYY-MM-DD`: the calendar date at the station. |
| <a id="testerkit_station_day_label-station_definition"></a>`station_definition` | string or list of string |  |  | Only runs on this station definition, by its file name without `.yaml`, or on one in a list; left out, every one. |
| <a id="testerkit_station_day_label-station_hostname"></a>`station_hostname` | string or list of string |  |  | Only runs from the computer with this name, or from one in a list; left out, every computer. |
| <a id="testerkit_station_day_label-until"></a>`until` | string |  |  | Last station day, `YYYY-MM-DD`, itself included. |
| <a id="testerkit_station_day_label-uut_part_number"></a>`uut_part_number` | string or list of string |  |  | Only runs of this part number, or of one in a list; left out, every part. |
<!-- GENERATED:mcp-tools:end -->
