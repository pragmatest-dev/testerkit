# HTTP API

Every HTTP route, what it takes and what it returns.

<!-- GENERATED:http-api:start -->
## Conventions

See [Launch requests](../runs/launch-requests.md).

- Every route is under `/api`. It reads and writes JSON, except a route that sends a saved file or a web page.
- A whole number outside the signed 64-bit range, such as a register value of `18446744073709551615`, is sent as text with its digits.
- A query parameter the route does not list is refused with `400`.
- A list that takes `limit` returns at most that many rows.
- A list that takes `cursor` gives the newest entries first. Its `total` says how many match the filters, and its `next_cursor`, sent back as `cursor` with the same filters, reads the older ones. The last page has no `next_cursor`.
- Every error is an `application/problem+json` body (RFC 9457).
- While an index is built, a route that reads it waits up to 10 seconds, then answers `503` with `Retry-After`, `files_read` and `files_total`.

## Definitions

See [Definitions and assets](../configuration/definitions-and-assets.md).

### `GET /api/assets`

List asset records (physical copies of instruments, fixtures, stations) and those that did not load.

Returns: an object with `assets`, `problems`.

### `GET /api/assets/{asset_id}`

Get an asset by file name, or by serial number when only one asset has it.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="asset_id"></a>`asset_id` | path | string | required |  | Name of the file in `assets/` without `.yaml`, or a serial number that only one asset has. |

Returns: an object with `id`, `kind`, `serial_number`, `location`, `instrument`, `fixture`, `station`, `hostname`, `uut_resource_name`, `resource_name`, `sites`, `instruments`, `cal_due`, `cal_last`, `cal_certificate`, `cal_lab`, `version`.

### `POST /api/discover`

Scan for connected instruments across all protocols.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="protocols"></a>`protocols` | query | list of string |  |  | Kind of connection to search, such as `visa`; repeat it for several, left out all are searched. |

Returns: an object with `success`, `count`, `protocols_scanned`, `available_protocols`, `resources`, `problems`.

### `GET /api/enum-reference`

Get the full abbreviation-to-enum reference table as markdown.

Returns: an object with `markdown`.

### `GET /api/enum/{abbrev}`

Resolve a datasheet abbreviation to its MeasurementFunction enum value(s).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="abbrev"></a>`abbrev` | path | string | required |  | Abbreviation from a datasheet, such as `FRES`. |

Returns: an object with `term`, `candidates`, `message`.

### `GET /api/fixtures`

List every fixture file: the fixtures that loaded and the files that did not.

Returns: an object with `fixtures`, `problems`.

### `GET /api/fixtures/{fixture_id}`

Get a fixture by id.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="fixture_id"></a>`fixture_id` | path | string | required |  | Name of the file in `fixtures/` without `.yaml`. |

Returns: an object with `id`, `name`, `base`, `parts`, `stations`, `serialized`, `manufacturer`, `model`, `revision`, `uut_resource_name`, `driver`, `resource_name`, `instruments`, `connections`, `sites`, `description`, `files`, `version`.

### `GET /api/instruments`

List every instrument definition: those that loaded and the files that did not.

Returns: an object with `instruments`, `problems`.

### `GET /api/instruments/types`

List distinct instrument `type` values present in the catalog.

Returns: an object with `instrument_types`, `problems`.

### `GET /api/instruments/{id}`

Get an instrument definition by type or ID.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="id"></a>`id` | path | string | required |  | Name of the file in `instruments/` without `.yaml`, or a kind of instrument such as `dmm`. |

Returns: an object with `id`, `manufacturer`, `model`, `name`, `description`, `type`, `base`, `datasheet`, `revision`, `driver`, `interfaces`, `form_factor`, `channels`, `attributes`, `capabilities`, `files`, `version`.

### `GET /api/match`

Match part requirements to station capabilities.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="part_definition"></a>`part_definition` | query | string | required |  | Part to check: its file name in `parts/` without `.yaml`. |
| <a id="station_definition"></a>`station_definition` | query | string |  |  | Check only this station, in detail: its file name in `stations/` without `.yaml`. |

Returns: an object with `id`, `name`, `location`, `coverage`, `satisfied`, `total`, `missing`, `problems`, `unchecked`, `notes`, `compatible`, `matches` or an object with `part_definition`, `stations`.

### `POST /api/new/{entity_type}`

Create an entity from a shipped template (an instrument definition).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="entity_type"></a>`entity_type` | path | string | required |  | Kind of file to create: `instrument`. |

Body: [NewRequest](#newrequest).

Returns: an object with `success`, `id`, `path`, `template`.

### `GET /api/open`

Get URL to view an entity in the browser UI.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="type"></a>`type` | query | string | required | `part`, `station`, `run`, `fixture` | What to open. |
| <a id="get-apiopen-id"></a>`id` | query | string | required |  | Id of the run, or the name of the file without `.yaml`. |
| <a id="base_url"></a>`base_url` | query | string |  |  | Address of the operator interface; left out, the running `testerkit serve` of this project, or `http://localhost:8000` when none runs; over HTTP, the address of the request. |

Returns: an object with `success`, `url`, `message`.

### `GET /api/parts`

List every part file: the parts that loaded and the files that did not.

Returns: an object with `parts`, `problems`.

### `GET /api/parts/{part_id}`

Get a part specification by ID.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="part_id"></a>`part_id` | path | string | required |  | Name of the file in `parts/` without `.yaml`. |

Returns: an object with `id`, `name`, `part_number`, `base`, `description`, `revision`, `datasheet`, `schematic`, `driver`, `pins`, `signal_groups`, `characteristics`, `files`, `version`.

### `GET /api/parts/{part_id}/requirements`

Get required capabilities for a part.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apipartspart_idrequirements-part_id"></a>`part_id` | path | string | required |  | Name of the file in `parts/` without `.yaml`. |

Returns: an object with `part_definition`, `requirements`.

### `GET /api/profiles`

List every profile: the profiles that loaded and the ones that did not.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="test_phase"></a>`test_phase` | query | string |  |  | Only profiles of this phase. |
| <a id="sequence"></a>`sequence` | query | string |  |  | Only profiles for this sequence. |

Returns: an object with `profiles`, `problems`.

### `GET /api/profiles/{profile_id}`

Get a profile by id, with its sequence's steps resolved.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="profile_id"></a>`profile_id` | path | string | required |  | Name of the file in `profiles/` without `.yaml`. |

Returns: an object with `id`, `config`, `steps`, `keys`, `version`.

### `GET /api/read`

Read a project file or template.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="path"></a>`path` | query | string | required |  | File to read, from the project folder, or `template:<name>` or `docs:<page>`. |
| <a id="project"></a>`project` | query | string |  |  | Folder of the project; only the one that the server was started in is accepted, so it can be left out. |

Returns: an object with `type`, `name`, `content`, `notes` or an object with `type`, `path`, `contents` or an object with `type`, `path`, `content`.

### `POST /api/save/{entity_type}/{entity_id}`

Create or update an entity (station, part, sequence, fixture, etc.).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="post-apisaveentity_typeentity_id-entity_type"></a>`entity_type` | path | string | required | `station`, `part`, `sequence`, `fixture`, `instrument`, `asset`, `profile`, `test` | Kind of file. |
| <a id="entity_id"></a>`entity_id` | path | string | required |  | Name of the file without `.yaml`. |

Body: [SaveRequest](#saverequest).

Returns: an object with `success`, `id`, `path`, `diff`, `version`, `warnings`.

### `GET /api/schema/{yaml_type}`

Get JSON Schema for a TesterKit YAML file type.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="yaml_type"></a>`yaml_type` | path | string | required | `instrument`, `part`, `station`, `fixture`, `asset`, `project`, `profile`, `sequence` | Kind of file. |

Returns: an object with `success`, `type`, `schema`.

### `GET /api/sequences`

List every sequence file: the sequences that loaded and the files that did not.

Returns: an object with `sequences`, `problems`.

### `GET /api/sequences/{name}`

Get a sequence by id.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="name"></a>`name` | path | string | required |  | Name of the file in `sequences/` without `.yaml`. |

Returns: an object with `id`, `description`, `parts`, `roles`, `reserve`, `params`, `sweeps`, `limits`, `retry`, `prompts`, `mocks`, `marks`, `auto_answers`, `on_fail`, `on_error`, `timeout_seconds`, `setup`, `main`, `cleanup`, `version`.

### `GET /api/stations`

List every station file: the stations that loaded and the files that did not.

Returns: an object with `stations`, `problems`.

### `GET /api/stations/{station_id}`

Get a station configuration by ID.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="station_id"></a>`station_id` | path | string | required |  | Name of the file in `stations/` without `.yaml`. |

Returns: an object with `id`, `name`, `base`, `hostname`, `location`, `manufacturer`, `model`, `revision`, `timezone`, `description`, `instruments`, `files`, `version`.

### `GET /api/stations/{station_id}/capabilities`

Get capabilities provided by a station.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apistationsstation_idcapabilities-station_id"></a>`station_id` | path | string | required |  | Name of the file in `stations/` without `.yaml`. |

Returns: an object with `station_definition`, `capabilities`.

### `GET /api/validate`

Validate a project file or folder, or the whole project when `path` is left out, as `testerkit validate --json` does: each file with its status, errors, warnings and notes.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apivalidate-path"></a>`path` | query | string |  |  | File or folder to check; left out, the whole project. |
| <a id="get-apivalidate-project"></a>`project` | query | string |  |  | Folder of the project; only the one that the server was started in is accepted, so it can be left out. |

Returns: an object with `files`, `passed`, `failed`, `not_checked`.

## API description

See [External systems](../integrations/external-systems.md).

### `GET /api/docs`

Swagger UI live API explorer.

### `GET /api/openapi.json`

OpenAPI 3.0 schema for the TesterKit HTTP API.

### `GET /api/redoc`

ReDoc rendering of the OpenAPI schema.

## Runs

See [Launch requests](../runs/launch-requests.md).

### `GET /api/active`

List currently running tests.

Returns: an object with `active_runs`.

### `GET /api/runs`

List test runs, newest first.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="limit"></a>`limit` | query | integer | `50` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="uut_serial_number"></a>`uut_serial_number` | query | string |  |  | Only runs of the unit with this serial number. |
| <a id="uut_part_number"></a>`uut_part_number` | query | string |  |  | Only runs of this part number. |
| <a id="uut_lot_number"></a>`uut_lot_number` | query | string |  |  | Only runs of this lot. |
| <a id="get-apiruns-station_definition"></a>`station_definition` | query | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="station_hostname"></a>`station_hostname` | query | string |  |  | Only runs from the computer with this name. |
| <a id="get-apiruns-test_phase"></a>`test_phase` | query | string |  |  | Only runs of this phase. |
| <a id="outcome"></a>`outcome` | query | object |  |  | Only runs with this result: `passed`, `failed`, `errored`, `skipped`, `done`, `terminated` or `aborted`. |
| <a id="get-apiruns-profile_id"></a>`profile_id` | query | string |  |  | Only runs with this test profile. |
| <a id="sequence_id"></a>`sequence_id` | query | string |  |  | Only runs of this sequence. |
| <a id="instrument_role"></a>`instrument_role` | query | string |  |  | Only runs that recorded an instrument under this role, such as `dmm`. |
| <a id="instrument_serial_number"></a>`instrument_serial_number` | query | string |  |  | Only runs that recorded an instrument with this serial number; mocks are left out. |
| <a id="project_name"></a>`project_name` | query | string |  |  | Only runs of the project with this name, without regard to capitals: the `name` in its `testerkit.yaml`. |
| <a id="git_remote"></a>`git_remote` | query | string |  |  | Only runs of the repository at this address; without `project_name`, only those that saved no project name, so runs of named projects are left out. |
| <a id="since"></a>`since` | query | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="until"></a>`until` | query | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="cursor"></a>`cursor` | query | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |

Returns: an object with `total`, `next_cursor`, `runs`.

### `POST /api/runs`

Start a new test run.

Body: [LaunchRequest](#launchrequest).

Returns: an object with `run_id`, `status`, `live_url`, `warning`.

### `GET /api/runs/refused`

List the runs the index could not show, with the reason each was refused.

Returns: an object with `summary`, `runs`.

### `POST /api/runs/refused/recover`

Try every refused run once and report what happened to each.

Returns: an object with `recovered`, `still_missing`, `no_longer_on_disk`, `end_not_saved`, `runs`.

### `GET /api/runs/{run_id}`

Get a specific test run with steps, instruments, and measurements.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="run_id"></a>`run_id` | path | string | required |  | The run's id, or a start of it that only one run has. |
| <a id="include_incomplete"></a>`include_incomplete` | query | boolean | `false` |  | Also gives the steps that are running or have not started. |

Returns: [RunView](data-models.md#runview).

### `GET /api/runs/{run_id}/history`

The evidence for why a reading failed: every reading like it, side by side.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idhistory-run_id"></a>`run_id` | path | string | required |  | The run's id, or a start of it that only one run has. |
| <a id="measurement_name"></a>`measurement_name` | query | string |  |  | Look at this measurement at every condition, passed or failed; left out, at every failed reading of the run. |

Returns: an object with `run_id`, `uut_serial_number`, `message`, `never_changed`, `readings`, `overview`, `overview_checks_left_out`, `text`.

### `GET /api/runs/{run_id}/measurements`

Get measurements for a test run.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idmeasurements-run_id"></a>`run_id` | path | string | required |  | The run's id, or a start of it that only one run has. |

Returns: an object with `measurements`.

### `GET /api/runs/{run_id}/ref`

Materialize a measurement-output ref URI to its underlying data.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idref-run_id"></a>`run_id` | path | string | required |  | The run's id, or a start of it that only one run has. |
| <a id="uri"></a>`uri` | query | string | required |  | Address of the saved file or recording, exactly as an output of the run gives it. |

### `GET /api/runs/{run_id}/status`

Status of any run in the project this server serves, however it was started.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idstatus-run_id"></a>`run_id` | path | string | required |  | The run's id, or a start of it that only one run has. |

Returns: an object with `run_id`, `status`, `outcome`, `message`, `warning`, `started_at`, `ended_at`, `progress_pct`, `current_step`, `sequence_id`.

### `GET /api/runs/{run_id}/steps`

List steps for a run, ordered by step_index.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idsteps-run_id"></a>`run_id` | path | string | required |  | The run's id, or a start of it that only one run has. |
| <a id="get-apirunsrun_idsteps-include_incomplete"></a>`include_incomplete` | query | boolean | `false` |  | Also gives the steps that are running or have not started. |

Returns: an object with `steps`.

### `GET /api/runs/{run_id}/steps/tree`

Hierarchical step tree built from `step_path`.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idstepstree-run_id"></a>`run_id` | path | string | required |  | The run's id, or a start of it that only one run has. |
| <a id="get-apirunsrun_idstepstree-include_incomplete"></a>`include_incomplete` | query | boolean | `false` |  | Also gives the steps that are running or have not started. |

Returns: an object with `tree`.

## Prompts

See [Answer a prompt](../runs/answer-a-prompt.md).

### `GET /api/prompts`

List the open prompts of the project (every run's), optionally of one run or session.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apiprompts-run_id"></a>`run_id` | query | string |  |  | Only prompts of this run, by its full id. |
| <a id="session_id"></a>`session_id` | query | string |  |  | Only prompts of this session, by its full id. |

Returns: an object with `prompts`.

### `GET /api/prompts/{prompt_id}`

Get one open prompt, with its choices and input type.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="prompt_id"></a>`prompt_id` | path | string | required |  | Id of the prompt. |

Returns: an object with `id`, `type`, `title`, `message`, `session_id`, `run_id`, `step_name`, `choices`, `input_type`, `agent_answers_allowed`, `suggestions`, `opened_at`, `image`.

### `POST /api/prompts/{prompt_id}/answer`

Offer an answer to an open prompt; the asking run takes the first valid offer.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="post-apipromptsprompt_idanswer-prompt_id"></a>`prompt_id` | path | string | required |  | Id of the prompt. |

Body: [PromptAnswerRequest](#promptanswerrequest).

Returns: an object with `status`.

## Data

See [Data model](../data/data-model.md).

### `GET /api/channels`

List known channels from the channel registry.

Returns: an object with `channels`.

### `GET /api/channels/_recent`

Channel registry + recent samples per channel.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="last_n"></a>`last_n` | query | integer | `50` |  | How many of the newest samples of each channel are given. |

Returns: an object with `channels`.

### `GET /api/channels/{channel_id}`

Query channel data.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="channel_id"></a>`channel_id` | path | string | required |  | Name of the channel, such as `scope.ch1_waveform`. |
| <a id="get-apichannelschannel_id-session_id"></a>`session_id` | query | string |  |  | Only samples of this session. |
| <a id="get-apichannelschannel_id-since"></a>`since` | query | string |  |  | Only samples from this time on, as an ISO 8601 time. |
| <a id="get-apichannelschannel_id-until"></a>`until` | query | string |  |  | Only samples up to this time, as an ISO 8601 time. |
| <a id="get-apichannelschannel_id-last_n"></a>`last_n` | query | integer |  |  | Only the newest samples, at most this many. |
| <a id="max_points"></a>`max_points` | query | integer |  |  | Reduce the answer to at most this many samples that keep the shape of the curve. |
| <a id="get-apichannelschannel_id-instrument_role"></a>`instrument_role` | query | string |  |  | Only samples that the instrument with this role read. |
| <a id="instrument_channel"></a>`instrument_channel` | query | string |  |  | Only samples from this channel of the instrument. |
| <a id="uut_pin"></a>`uut_pin` | query | string |  |  | Only samples read at this pin of the unit; an empty text selects samples without a pin. |
| <a id="site_index"></a>`site_index` | query | integer or string |  |  | Only samples of the site with this number in a run with several sites (the first is 0); an empty text selects samples from outside one. |
| <a id="kind"></a>`kind` | query | string |  | `number`, `bool`, `text`, `list`, `dict` | Only samples of one kind of value. |
| <a id="writer_key"></a>`writer_key` | query | string |  |  | Only samples of one writer (one producing process): the first 8 characters of the writer id stored in the file, as in each sample's `writer_key`; an empty text selects samples TesterKit 0.7 wrote. |

Returns: an object with `channel_id`, `data` or an object with `channel_id`, `streams`.

### `GET /api/events`

Query events from the event store.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apievents-session_id"></a>`session_id` | query | string |  |  | Only events of this session, by its full id. |
| <a id="event_type"></a>`event_type` | query | string |  | `channel.checkpointed`, `channel.ended`, `channel.started`, `file.checkpointed`, `file.ended`, `file.started`, `instrument.configured`, `instrument.connected`, `instrument.disconnected`, `instrument.identity_verified`, `instrument.released`, `instrument.reserved`, `instrument.set`, `measurement.recorded`, `output.recorded`, `prompt.answer_offered`, `prompt.answered`, `prompt.opened`, `route.closed`, `route.opened`, `run.ended`, `run.materialized`, `run.started`, `session.ended`, `session.started`, `site.ended`, `site.started`, `step.ended`, `step.started`, `steps.discovered`, `sync.arrived`, `sync.released`, `vector.ended`, `vector.started`, `warning.raised` | Only events of this type, such as `session.started`. |
| <a id="get-apievents-instrument_role"></a>`instrument_role` | query | string |  |  | Only events of the instrument with this role. |
| <a id="get-apievents-since"></a>`since` | query | string |  |  | Only events after this time, as an ISO 8601 time. |
| <a id="get-apievents-limit"></a>`limit` | query | integer | `100` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="get-apievents-cursor"></a>`cursor` | query | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |
| <a id="get-apievents-until"></a>`until` | query | string |  |  | Only events up to this time, itself included, as an ISO 8601 time; a date includes that day. |

Returns: an object with `total`, `next_cursor`, `events`.

### `GET /api/files`

List FileStore artifacts from the catalog.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apifiles-uri"></a>`uri` | query | string |  |  | Only the file with this `file://` address. |
| <a id="get-apifiles-session_id"></a>`session_id` | query | string |  |  | Only files that this session saved. |
| <a id="get-apifiles-run_id"></a>`run_id` | query | string |  |  | Only files of this run. |
| <a id="get-apifiles-limit"></a>`limit` | query | integer | `50` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="get-apifiles-cursor"></a>`cursor` | query | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |

Returns: an object with `total`, `next_cursor`, `files`.

### `GET /api/files/content`

Serve a FileStore artifact directly by `file://` URI.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apifilescontent-uri"></a>`uri` | query | string | required |  | Address of the file, as `file://<date>/<session id>/<file name>`, or `file://_content/<file name>` for a file kept once, such as a picture. |

### `GET /api/sessions`

List known sessions.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apisessions-limit"></a>`limit` | query | integer | `100` |  | How many entries the answer has at most; the newest ones are given. |
| <a id="get-apisessions-cursor"></a>`cursor` | query | string |  |  | The `next_cursor` of an earlier answer with the same filters, for the entries that follow it; left out, the newest. |

Returns: an object with `total`, `next_cursor`, `sessions`.

### `GET /api/sessions/{session_id}`

Get events for a specific session.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apisessionssession_id-session_id"></a>`session_id` | path | string | required |  | Full id of the session. |

Returns: an object with `session_id`, `events`.

## Metrics

See [Metrics](../analysis/metrics.md).

### `POST /api/metrics/input-set-cells`

Cells of one measurement identity over a window of station days (final attempts only unless `include_retried`): one row per input set, scope, outcome, attempt and limit set, from the local measurements day summary.

Body: [InputSetCellsRequest](#inputsetcellsrequest).

Returns: an object with `data`.

### `POST /api/metrics/input-set-cells/batch`

Several `/metrics/input-set-cells` requests in one call: `{"requests": [...]}`, answered as `{"data": [...]}` with one element per request in the same order, each exactly the single route's response.

Body: [InputSetCellsBatchRequest](#inputsetcellsbatchrequest).

Returns: an object with `data`.

### `POST /api/metrics/input-set-days`

The cells of `/metrics/input-set-cells` one station day at a time (same request and filters, no cross-day fold), oldest day first: a cell's trend is its rows across the days.

Body: [InputSetCellsRequest](#inputsetcellsrequest).

Returns: an object with `data`.

### `POST /api/metrics/input-set-values`

Raw measurement rows of one cell: its `input_set_code`, `outcome` and limit set (`limit_low` / `limit_high` / `limit_comparator`, matched exactly, null included) over the window or, with `day`, one station day of it.

Body: [InputSetValuesRequest](#inputsetvaluesrequest).

Returns: an object with `data`.

### `POST /api/metrics/input-sets`

The input sets seen on one measurement identity: each one's `input_set_code` (as a cell carries it) and its full canonical set, a JSON list of input entries.

Body: [MeasurementIdentity](#measurementidentity).

Returns: an object with `data`.

### `GET /api/metrics/measurement-identities`

The measurement identities (step, name, characteristic ID, pin) seen on each part, hostname and station definition, narrowed to `uut_part_number`, `station_hostname` and `station_definition` when given.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsmeasurement-identities-uut_part_number"></a>`uut_part_number` | query | string |  |  | Only measurements of this part number. |
| <a id="get-apimetricsmeasurement-identities-station_hostname"></a>`station_hostname` | query | string |  |  | Only measurements from the computer with this name. |
| <a id="get-apimetricsmeasurement-identities-station_definition"></a>`station_definition` | query | string |  |  | Only measurements on this station definition, by its file name without `.yaml`. |

Returns: an object with `data`.

### `GET /api/metrics/pareto`

Top failure modes.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricspareto-uut_part_number"></a>`uut_part_number` | query | string |  |  | Only runs of this part number. |
| <a id="get-apimetricspareto-station_hostname"></a>`station_hostname` | query | string |  |  | Only runs from the computer with this name. |
| <a id="get-apimetricspareto-station_definition"></a>`station_definition` | query | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="get-apimetricspareto-uut_lot_number"></a>`uut_lot_number` | query | string |  |  | Only runs of this lot. |
| <a id="get-apimetricspareto-profile_id"></a>`profile_id` | query | string |  |  | Only runs with this test profile. |
| <a id="get-apimetricspareto-sequence_id"></a>`sequence_id` | query | string |  |  | Only runs of this sequence. |
| <a id="get-apimetricspareto-test_phase"></a>`test_phase` | query | string |  |  | Only runs of this phase, or `all` for every phase. |
| <a id="get-apimetricspareto-since"></a>`since` | query | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricspareto-until"></a>`until` | query | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="top_n"></a>`top_n` | query | integer | `10` |  | How many of the most frequent failures are listed. |

Returns: an object with `data`.

### `GET /api/metrics/ppk`

Process performance.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsppk-uut_part_number"></a>`uut_part_number` | query | string |  |  | Only runs of this part number. |
| <a id="get-apimetricsppk-station_hostname"></a>`station_hostname` | query | string |  |  | Only runs from the computer with this name. |
| <a id="get-apimetricsppk-station_definition"></a>`station_definition` | query | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="get-apimetricsppk-uut_lot_number"></a>`uut_lot_number` | query | string |  |  | Only runs of this lot. |
| <a id="get-apimetricsppk-profile_id"></a>`profile_id` | query | string |  |  | Only runs with this test profile. |
| <a id="get-apimetricsppk-sequence_id"></a>`sequence_id` | query | string |  |  | Only runs of this sequence. |
| <a id="get-apimetricsppk-test_phase"></a>`test_phase` | query | string |  |  | Only runs of this phase, or `all` for every phase. |
| <a id="get-apimetricsppk-since"></a>`since` | query | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricsppk-until"></a>`until` | query | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="min_samples"></a>`min_samples` | query | integer | `10` |  | How many readings a measurement must have to be listed. |
| <a id="readings"></a>`readings` | query | string | `first` | `first`, `last`, `all` | Which readings count when a unit was measured more than once: its `first` ever, its `last` or `all`. |

Returns: an object with `data`.

### `GET /api/metrics/retest`

Retest rates.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsretest-uut_part_number"></a>`uut_part_number` | query | string |  |  | Only runs of this part number. |
| <a id="get-apimetricsretest-station_hostname"></a>`station_hostname` | query | string |  |  | Only runs from the computer with this name. |
| <a id="get-apimetricsretest-station_definition"></a>`station_definition` | query | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="get-apimetricsretest-uut_lot_number"></a>`uut_lot_number` | query | string |  |  | Only runs of this lot. |
| <a id="get-apimetricsretest-profile_id"></a>`profile_id` | query | string |  |  | Only runs with this test profile. |
| <a id="get-apimetricsretest-sequence_id"></a>`sequence_id` | query | string |  |  | Only runs of this sequence. |
| <a id="get-apimetricsretest-test_phase"></a>`test_phase` | query | string |  |  | Only runs of this phase, or `all` for every phase. |
| <a id="get-apimetricsretest-since"></a>`since` | query | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricsretest-until"></a>`until` | query | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="period"></a>`period` | query | string | `day` | `day`, `week`, `month` | Length of time that one row of the answer covers. |

Returns: an object with `data`.

### `GET /api/metrics/station-day-label`

The label for the station days of the runs of `uut_part_number`, `station_hostname` and `station_definition` (each repeatable, as `?station_hostname=a&station_hostname=b`; each narrows when given) whose station day falls in `since` ..

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsstation-day-label-uut_part_number"></a>`uut_part_number` | query | list of string |  |  | Only runs of this part number; repeat it for several. |
| <a id="get-apimetricsstation-day-label-station_hostname"></a>`station_hostname` | query | list of string |  |  | Only runs from the computer with this name; repeat it for several. |
| <a id="get-apimetricsstation-day-label-station_definition"></a>`station_definition` | query | list of string |  |  | Only runs on this station definition; repeat it for several. |
| <a id="get-apimetricsstation-day-label-since"></a>`since` | query | string |  |  | First station day, `YYYY-MM-DD`: the calendar date at the station. |
| <a id="get-apimetricsstation-day-label-until"></a>`until` | query | string |  |  | Last station day, `YYYY-MM-DD`, itself included. |

Returns: an object with `data`.

### `GET /api/metrics/time-loss`

Time lost to failures/errors.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricstime-loss-uut_part_number"></a>`uut_part_number` | query | string |  |  | Only runs of this part number. |
| <a id="get-apimetricstime-loss-station_hostname"></a>`station_hostname` | query | string |  |  | Only runs from the computer with this name. |
| <a id="get-apimetricstime-loss-station_definition"></a>`station_definition` | query | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="get-apimetricstime-loss-uut_lot_number"></a>`uut_lot_number` | query | string |  |  | Only runs of this lot. |
| <a id="get-apimetricstime-loss-profile_id"></a>`profile_id` | query | string |  |  | Only runs with this test profile. |
| <a id="get-apimetricstime-loss-sequence_id"></a>`sequence_id` | query | string |  |  | Only runs of this sequence. |
| <a id="get-apimetricstime-loss-test_phase"></a>`test_phase` | query | string |  |  | Only runs of this phase, or `all` for every phase. |
| <a id="get-apimetricstime-loss-since"></a>`since` | query | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricstime-loss-until"></a>`until` | query | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricstime-loss-period"></a>`period` | query | string | `day` | `day`, `week`, `month` | Length of time that one row of the answer covers. |

Returns: an object with `data`.

### `GET /api/metrics/trend`

Yield trend.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricstrend-uut_part_number"></a>`uut_part_number` | query | string |  |  | Only runs of this part number. |
| <a id="get-apimetricstrend-station_hostname"></a>`station_hostname` | query | string |  |  | Only runs from the computer with this name. |
| <a id="get-apimetricstrend-station_definition"></a>`station_definition` | query | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="get-apimetricstrend-uut_lot_number"></a>`uut_lot_number` | query | string |  |  | Only runs of this lot. |
| <a id="get-apimetricstrend-profile_id"></a>`profile_id` | query | string |  |  | Only runs with this test profile. |
| <a id="get-apimetricstrend-sequence_id"></a>`sequence_id` | query | string |  |  | Only runs of this sequence. |
| <a id="get-apimetricstrend-test_phase"></a>`test_phase` | query | string |  |  | Only runs of this phase, or `all` for every phase. |
| <a id="get-apimetricstrend-since"></a>`since` | query | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricstrend-until"></a>`until` | query | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricstrend-period"></a>`period` | query | string | `day` | `day`, `week`, `month` | Length of time that one row of the answer covers. |

Returns: an object with `data`.

### `GET /api/metrics/yield`

Yield — FPY, final yield, total yield, runs per unit, RTY, DPMO per (part, hostname, station definition, phase, sequence, period).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsyield-uut_part_number"></a>`uut_part_number` | query | string |  |  | Only runs of this part number. |
| <a id="get-apimetricsyield-station_hostname"></a>`station_hostname` | query | string |  |  | Only runs from the computer with this name. |
| <a id="get-apimetricsyield-station_definition"></a>`station_definition` | query | string |  |  | Only runs on this station definition, by its file name without `.yaml`. |
| <a id="get-apimetricsyield-uut_lot_number"></a>`uut_lot_number` | query | string |  |  | Only runs of this lot. |
| <a id="get-apimetricsyield-profile_id"></a>`profile_id` | query | string |  |  | Only runs with this test profile. |
| <a id="get-apimetricsyield-sequence_id"></a>`sequence_id` | query | string |  |  | Only runs of this sequence. |
| <a id="get-apimetricsyield-test_phase"></a>`test_phase` | query | string |  |  | Only runs of this phase, or `all` for every phase. |
| <a id="get-apimetricsyield-since"></a>`since` | query | string |  |  | First day or time of the period, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricsyield-until"></a>`until` | query | string |  |  | Last day or time of the period, itself included, as ISO 8601; a date is the station's day. |
| <a id="get-apimetricsyield-period"></a>`period` | query | string | `day` | `day`, `week`, `month` | Length of time that one row of the answer covers. |

Returns: an object with `data`.

## Request bodies

### `FieldRef`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="fieldref-name"></a>`name` | str | required | Name of the value. |
| <a id="role"></a>`role` | `input` or `output` or `measurement` | required | What the value is: an `input`, an `output` or a `measurement`. |
| <a id="value_type"></a>`value_type` | str or None |  | Type of the value, needed only when one name has values of several types. |

### `InputSetCell`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="attempt"></a>`attempt` | `final` or `retried` | required | `final` for the last attempts, `retried` for those that a retry replaced. |
| <a id="characteristic"></a>`characteristic` | str or None |  | Characteristic of the measurement; empty when it has none. |
| <a id="input_set_code"></a>`input_set_code` | str | required | Code of the input set: readings with the same code were taken with the same inputs. |
| <a id="limit_comparator"></a>`limit_comparator` | str or None |  | How the readings were compared with the limits, such as `GELE`. |
| <a id="limit_high"></a>`limit_high` | float or None |  | Upper limit that the readings were judged with. |
| <a id="limit_low"></a>`limit_low` | float or None |  | Lower limit that the readings were judged with. |
| <a id="m2"></a>`m2` | float or None |  | Sum of the squared distances from the average; divided by `n - 1` it gives the variance. |
| <a id="mean"></a>`mean` | float or None |  | Average of the readings. |
| <a id="inputsetcell-measurement_name"></a>`measurement_name` | str or None |  | Name of the measurement. |
| <a id="measurement_outcome"></a>`measurement_outcome` | str or None |  | Result of the readings, such as `passed`. |
| <a id="measurement_unit"></a>`measurement_unit` | str or None |  | Unit of the readings. |
| <a id="n"></a>`n` | int | required | Number of readings that have a number; the statistics cover only these. |
| <a id="row_count"></a>`row_count` | int | required | Number of readings, also those without a usable number. |
| <a id="run_rehearsal"></a>`run_rehearsal` | bool or None |  | True for a rehearsal; empty for every other run. |
| <a id="inputsetcell-sequence_id"></a>`sequence_id` | str or None |  | Sequence of the runs; empty for runs without one. |
| <a id="inputsetcell-station_definition"></a>`station_definition` | str or None |  | Station definition that the runs used: its file name without `.yaml`. |
| <a id="inputsetcell-station_hostname"></a>`station_hostname` | str or None |  | Name of the station's computer. |
| <a id="step_path"></a>`step_path` | str or None |  | Path of the step that has the measurement, such as `rail/check`. |
| <a id="step_target"></a>`step_target` | str or None |  | What the step runs, such as a test function with its file. |
| <a id="inputsetcell-test_phase"></a>`test_phase` | str or None |  | Phase of the runs, such as `production`. |
| <a id="inputsetcell-uut_part_number"></a>`uut_part_number` | str or None |  | Part number of the units. |
| <a id="inputsetcell-uut_pin"></a>`uut_pin` | str or None |  | Pin of the measurement; empty when it has none. |
| <a id="vmax"></a>`vmax` | float or None |  | Highest reading. |
| <a id="vmin"></a>`vmin` | float or None |  | Lowest reading. |

### `InputSetCellsBatchRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="requests"></a>`requests` | list[[InputSetCellsRequest](#inputsetcellsrequest)] | required | Requests that are answered together, in this order. |

### `InputSetCellsRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="inputsetcellsrequest-characteristic"></a>`characteristic` | str or None |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="include_retried"></a>`include_retried` | bool | `false` | Also gives the attempts that a retry replaced. |
| <a id="input_set_codes"></a>`input_set_codes` | list[str] or None |  | Only these input sets, by their `input_set_code`. |
| <a id="inputsetcellsrequest-measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="inputsetcellsrequest-sequence_id"></a>`sequence_id` | str or None |  | Only this sequence. |
| <a id="inputsetcellsrequest-since"></a>`since` | date | required | First day of the period, `YYYY-MM-DD`, in the local time of each station. |
| <a id="inputsetcellsrequest-station_definition"></a>`station_definition` | str or None |  | Only this station definition, by its file name without `.yaml`. |
| <a id="inputsetcellsrequest-station_hostname"></a>`station_hostname` | str or None |  | Only the computer with this name. |
| <a id="inputsetcellsrequest-step_path"></a>`step_path` | str | required | Path of the step that has the measurement, such as `rail/check`. |
| <a id="inputsetcellsrequest-step_target"></a>`step_target` | str or None |  | Only the test of this file and function, as a row's `step_target` names it; left out, every test of the step. |
| <a id="inputsetcellsrequest-test_phase"></a>`test_phase` | list[str] or None |  | Only these phases; left out, all phases. |
| <a id="inputsetcellsrequest-until"></a>`until` | date or None |  | Last day of the period, `YYYY-MM-DD`, in the local time of each station; left out, up to now. |
| <a id="inputsetcellsrequest-uut_part_number"></a>`uut_part_number` | str or None |  | Only this part number. |
| <a id="inputsetcellsrequest-uut_pin"></a>`uut_pin` | str or None |  | Pin of the measurement; left out, only measurements without one. |

### `InputSetValuesRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="cell"></a>`cell` | [InputSetCell](#inputsetcell) or None |  | One entry of the answer of `input-set-cells`, in place of the separate filters. |
| <a id="inputsetvaluesrequest-characteristic"></a>`characteristic` | str or None |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="day"></a>`day` | date or None |  | Only this day of the period, `YYYY-MM-DD`. |
| <a id="include"></a>`include` | list[[FieldRef](#fieldref)] or None |  | Inputs and outputs that are added to each reading. |
| <a id="inputsetvaluesrequest-include_retried"></a>`include_retried` | bool | `false` | Also gives the attempts that a retry replaced. |
| <a id="inputsetvaluesrequest-input_set_code"></a>`input_set_code` | str | required | Input set whose readings are wanted, by its `input_set_code`. |
| <a id="inputsetvaluesrequest-input_set_codes"></a>`input_set_codes` | list[str] or None |  | Only these input sets, by their `input_set_code`. |
| <a id="inputsetvaluesrequest-limit_comparator"></a>`limit_comparator` | str or None |  | Only readings that were judged with this comparator. |
| <a id="inputsetvaluesrequest-limit_high"></a>`limit_high` | float or None |  | Only readings that were judged with this upper limit. |
| <a id="inputsetvaluesrequest-limit_low"></a>`limit_low` | float or None |  | Only readings that were judged with this lower limit; when any of the three limit fields is given, one that is left out must be empty in the reading. |
| <a id="inputsetvaluesrequest-measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="inputsetvaluesrequest-measurement_outcome"></a>`measurement_outcome` | str or None |  | Only readings with this result. |
| <a id="inputsetvaluesrequest-sequence_id"></a>`sequence_id` | str or None |  | Only this sequence. |
| <a id="inputsetvaluesrequest-since"></a>`since` | date | required | First day of the period, `YYYY-MM-DD`, in the local time of each station. |
| <a id="inputsetvaluesrequest-station_definition"></a>`station_definition` | str or None |  | Only this station definition, by its file name without `.yaml`. |
| <a id="inputsetvaluesrequest-station_hostname"></a>`station_hostname` | str or None |  | Only the computer with this name. |
| <a id="inputsetvaluesrequest-step_path"></a>`step_path` | str | required | Path of the step that has the measurement, such as `rail/check`. |
| <a id="inputsetvaluesrequest-step_target"></a>`step_target` | str or None |  | Only the test of this file and function, as a row's `step_target` names it; left out, every test of the step. |
| <a id="inputsetvaluesrequest-test_phase"></a>`test_phase` | list[str] or None |  | Only these phases; left out, all phases. |
| <a id="inputsetvaluesrequest-until"></a>`until` | date or None |  | Last day of the period, `YYYY-MM-DD`, in the local time of each station; left out, up to now. |
| <a id="inputsetvaluesrequest-uut_part_number"></a>`uut_part_number` | str or None |  | Only this part number. |
| <a id="inputsetvaluesrequest-uut_pin"></a>`uut_pin` | str or None |  | Pin of the measurement; left out, only measurements without one. |

### `LaunchRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="fixture_definition"></a>`fixture_definition` | str or None |  | Fixture that the run uses: its file name in `fixtures/` without `.yaml`. |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | str or None |  | Serial number of the fixture. |
| <a id="inline_profile"></a>`inline_profile` | [profile keys](profile-file.md#profile-keys) or None |  | Whole profile that is given here in place of a file; it can't be combined with `test_profile` or `no_test_profile`. |
| <a id="inline_sequence"></a>`inline_sequence` | [sequence keys](sequence-file.md#sequence-keys) or None |  | Whole sequence that is given here in place of a file; it can't be combined with `sequence` or `no_sequence`. |
| <a id="inputs"></a>`inputs` | dict[str, str or int or float] or None |  | Answers to the project's `required_inputs`, by name, as text or a number; these are not asked. |
| <a id="keyword"></a>`keyword` | str or None |  | Only tests whose name fits this `pytest` expression, as with the option `-k`. |
| <a id="mock_instruments"></a>`mock_instruments` | bool or None |  | `true` runs with mocks in place of the instruments, `false` with real ones; left out, the profile or the project decides. |
| <a id="no_sequence"></a>`no_sequence` | bool | `false` | `true` runs without a sequence, also when the project has a `default_sequence`. |
| <a id="no_test_profile"></a>`no_test_profile` | bool | `false` | `true` runs without a profile, also when the project has a `default_profile`. |
| <a id="operator_id"></a>`operator_id` | str or None |  | Who runs the test, such as a login name or badge number. |
| <a id="rehearse"></a>`rehearse` | bool | `false` | `true` asks for all that the phase asks for, and saves the run as a rehearsal, which does not count. |
| <a id="relayed"></a>`relayed` | list[str] or None |  | Required with `started_by: agent`, also when empty, if the request sends `inputs`, `uut_serial_number`, `uut_serial_numbers` or `uut_part_number`: the names of those that the user named or said yes to. |
| <a id="launchrequest-sequence"></a>`sequence` | str or None |  | Sequence that runs: its file name in `sequences/` without `.yaml`; left out, the project's `default_sequence`. |
| <a id="site"></a>`site` | str or None |  | Only this site, by its number from 0 or its name. |
| <a id="started_by"></a>`started_by` | `operator` or `agent` | `operator` | Who starts the run: `operator` for a person, `agent` for an AI agent. |
| <a id="launchrequest-station_definition"></a>`station_definition` | str or None |  | Station that the run uses: its file name in `stations/` without `.yaml`. |
| <a id="station_serial_number"></a>`station_serial_number` | str or None |  | Serial number of the station, in place of its file name. |
| <a id="test_path"></a>`test_path` | str or list[str] or None |  | What runs: a folder, a file or a test such as `tests/test_rail.py::test_rail`, or a list of them; with a sequence, only its steps that run these tests. |
| <a id="launchrequest-test_phase"></a>`test_phase` | str or None |  | Phase of the run, such as `production`. |
| <a id="test_profile"></a>`test_profile` | str or None |  | Profile that the run uses: its file name in `profiles/` without `.yaml`. |
| <a id="use_auto_answers"></a>`use_auto_answers` | bool | `false` | `true` gives the auto answers, so nothing is asked. |
| <a id="launchrequest-uut_lot_number"></a>`uut_lot_number` | str or None |  | Lot number of the unit. |
| <a id="launchrequest-uut_part_number"></a>`uut_part_number` | str or None |  | Part number of the unit. |
| <a id="uut_revision"></a>`uut_revision` | str or None |  | Revision of the unit. |
| <a id="launchrequest-uut_serial_number"></a>`uut_serial_number` | str or None |  | Serial number of the unit. |
| <a id="uut_serial_numbers"></a>`uut_serial_numbers` | dict[str, str] or None |  | Serial numbers of the units in a run with several sites, by the name of the site. |

### `MeasurementIdentity`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="measurementidentity-characteristic"></a>`characteristic` | str or None |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="measurementidentity-measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="measurementidentity-step_path"></a>`step_path` | str | required | Path of the step that has the measurement, such as `rail/check`. |
| <a id="measurementidentity-step_target"></a>`step_target` | str or None |  | Only the test of this file and function, as a row's `step_target` names it; left out, every test of the step. |
| <a id="measurementidentity-uut_pin"></a>`uut_pin` | str or None |  | Pin of the measurement; left out, only measurements without one. |

### `NewRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="newrequest-id"></a>`id` | str or None |  | File name of the new definition without `.yaml`; left out, the name of the template. |
| <a id="newrequest-project"></a>`project` | str or None |  | Folder of the project; only the one that the server was started in is accepted, so it can be left out. |
| <a id="template"></a>`template` | str | required | Shipped definition that is copied, such as `generic_dmm`. |

### `PromptAnswerRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="answered_by"></a>`answered_by` | `operator` or `agent` or `agent_relayed` | `operator` | Who chose the answer: `operator`, a person; `agent_relayed`, an AI agent that passes on an answer the user named or said yes to; or `agent`, an AI agent that chose it or worked it out, which a phase with `require_operator_answers` does not accept (every phase but `development`, unless turned off or on). |
| <a id="choice"></a>`choice` | int or None |  | Position of the chosen answer in `choices`, counted from 0. |
| <a id="confirmed"></a>`confirmed` | bool | `false` | `true` to continue, for a confirm prompt. |
| <a id="stopped"></a>`stopped` | bool | `false` | `true` stops the run. |
| <a id="value"></a>`value` | str or None |  | Text or number that was entered. |

### `SaveRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="content"></a>`content` | dict[str, Any] | required | Keys to change with their new values; a key that is left out stays, `null` removes one. |
| <a id="preview"></a>`preview` | bool | `false` | `true` returns the difference and saves nothing. |
| <a id="saverequest-project"></a>`project` | str or None |  | Folder of the project; only the one that the server was started in is accepted, so it can be left out. |
| <a id="version"></a>`version` | str or None |  | Version that reading the file gave; required to change an existing file, so that nobody else's change is lost. |

## Errors

See [Launch requests](../runs/launch-requests.md).

| Status | When |
|---|---|
| <a id="400"></a>`400` | a query parameter or a type that the route does not take |
| <a id="404"></a>`404` | what the request addresses does not exist |
| <a id="409"></a>`409` | a definition file that changed since it was read, or a channel read that mixes kinds of sample |
| <a id="415"></a>`415` | a saved value of a kind that cannot be sent |
| <a id="416"></a>`416` | a `Range` header outside the file |
| <a id="422"></a>`422` | the request is understood and its content cannot be used, or a definition file did not load |
| <a id="500"></a>`500` | an unexpected failure |
| <a id="502"></a>`502` | a saved value that could not be read |
| <a id="503"></a>`503` | a launch that could not be started, or an index that is still being built |

### `DefinitionProblemResponse`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="detail"></a>`detail` | str | required | What is wrong in this case. |
| <a id="problems"></a>`problems` | list[[ConfigProblem](#configproblem)] or None |  | Files that did not load, with the reason for each. |
| <a id="status"></a>`status` | int | `422` | HTTP status of the answer. |
| <a id="title"></a>`title` | str | `A definition file did not load` | Summary of the kind of problem. |
| <a id="definitionproblemresponse-type"></a>`type` | str | `definition-not-loaded` | Kind of problem, as a short name. |

### `RequestNotValidResponse`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="requestnotvalidresponse-detail"></a>`detail` | str | required | What is wrong in this case. |
| <a id="errors"></a>`errors` | list[[RequestErrorDetail](#requesterrordetail) or [ParameterErrorDetail](#parametererrordetail)] | required | Fields and parameters that are wrong, one entry for each. |
| <a id="requestnotvalidresponse-status"></a>`status` | int | `422` | HTTP status of the answer. |
| <a id="requestnotvalidresponse-title"></a>`title` | str | `Request not valid` | Summary of the kind of problem. |
| <a id="requestnotvalidresponse-type"></a>`type` | str | `request-not-valid` | Kind of problem, as a short name. |

### `ConfigProblem`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="field"></a>`field` | str or None |  | Key that is wrong, such as `limits.v_rail.low`. |
| <a id="file"></a>`file` | str | required | Path of the file. |
| <a id="fix"></a>`fix` | str or None |  | How to correct it. |
| <a id="configproblem-id"></a>`id` | str | required | File name without `.yaml`. |
| <a id="line"></a>`line` | int or None |  | Line of the problem, when it is known. |
| <a id="problem"></a>`problem` | str | required | What is wrong. |

### `RequestErrorDetail`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="requesterrordetail-detail"></a>`detail` | str | required | What is wrong with it. |
| <a id="pointer"></a>`pointer` | str | required | Field that is wrong, as a JSON Pointer such as `#/since`. |

### `ParameterErrorDetail`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="parametererrordetail-detail"></a>`detail` | str | required | What is wrong with it. |
| <a id="parameter"></a>`parameter` | str | required | Name of the query parameter that is wrong. |

### `IndexNotReadyResponse`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="indexnotreadyresponse-detail"></a>`detail` | str | required | What is wrong in this case. |
| <a id="files_read"></a>`files_read` | int | required | Files that the index has read. |
| <a id="files_total"></a>`files_total` | int or None |  | Files that it has to read; left out while they are listed. |
| <a id="indexnotreadyresponse-status"></a>`status` | int | `503` | HTTP status of the answer. |
| <a id="indexnotreadyresponse-title"></a>`title` | str | `The index is being built` | Summary of the kind of problem. |
| <a id="indexnotreadyresponse-type"></a>`type` | str | `index-not-ready` | Kind of problem, as a short name. |
<!-- GENERATED:http-api:end -->
