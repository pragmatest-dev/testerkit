# HTTP API

Every HTTP route, what it takes and what it returns.

<!-- GENERATED:http-api:start -->
## Conventions

See [Launch requests](../runs/launch-requests.md).

- Every route is under `/api` and reads and writes JSON.
- A query parameter the route does not list is refused with `400`.
- A list that takes `limit` returns at most that many rows.
- Every error is an `application/problem+json` body (RFC 9457).

## Definitions

See [Definitions and assets](../configuration/definitions-and-assets.md).

### `GET /api/assets`

List asset records (physical copies of instruments, fixtures, stations) and those that did not load.

Returns: an object with `assets`, `problems`.

### `GET /api/assets/{asset_id}`

Get an asset by file name, or by serial number when only one asset has it.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="asset_id"></a>`asset_id` | path | string | required |  |  |

Returns: an object with `id`, `kind`, `serial_number`, `location`, `instrument`, `fixture`, `station`, `hostname`, `uut_resource_name`, `resource_name`, `sites`, `instruments`, `cal_due`, `cal_last`, `cal_certificate`, `cal_lab`, `version`.

### `GET /api/discover`

Scan for connected instruments across all protocols.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="protocols"></a>`protocols` | query | list of string |  |  |  |

Returns: an object with `success`, `count`, `protocols_scanned`, `available_protocols`, `resources`.

### `GET /api/enum-reference`

Get the full abbreviation-to-enum reference table as markdown.

Returns: an object with `markdown`.

### `GET /api/enum/{abbrev}`

Resolve a datasheet abbreviation to its MeasurementFunction enum value(s).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="abbrev"></a>`abbrev` | path | string | required |  |  |

Returns: an object with `term`, `candidates`, `message`.

### `GET /api/fixtures`

List every fixture file: the fixtures that loaded and the files that did not.

Returns: an object with `fixtures`, `problems`.

### `GET /api/fixtures/{fixture_id}`

Get a fixture by id.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="fixture_id"></a>`fixture_id` | path | string | required |  |  |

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
| <a id="id"></a>`id` | path | string | required |  |  |

Returns: an object with `id`, `manufacturer`, `model`, `name`, `description`, `type`, `base`, `datasheet`, `revision`, `driver`, `interfaces`, `form_factor`, `channels`, `attributes`, `capabilities`, `files`, `version`.

### `GET /api/match`

Match part requirements to station capabilities.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="part_definition"></a>`part_definition` | query | string | required |  |  |
| <a id="station_definition"></a>`station_definition` | query | string |  |  |  |

Returns: an object with `id`, `name`, `location`, `coverage`, `satisfied`, `total`, `missing`, `problems`, `unchecked`, `compatible`, `matches` or an object with `part_id`, `stations`.

### `POST /api/new/{entity_type}`

Create an entity from a shipped template (an instrument definition).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="entity_type"></a>`entity_type` | path | string | required |  |  |

Body: [NewRequest](#newrequest).

Returns: an object with `success`, `id`, `path`, `template`.

### `GET /api/open`

Get URL to view an entity in the browser UI.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="type"></a>`type` | query | string | required |  |  |
| <a id="get-apiopen-id"></a>`id` | query | string | required |  |  |
| <a id="base_url"></a>`base_url` | query | string | `http://localhost:8000` |  |  |

Returns: an object with `success`, `url`, `message`.

### `GET /api/parts`

List every part file: the parts that loaded and the files that did not.

Returns: an object with `parts`, `problems`.

### `GET /api/parts/{part_id}`

Get a part specification by ID.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="part_id"></a>`part_id` | path | string | required |  |  |

Returns: an object with `id`, `name`, `part_number`, `base`, `description`, `revision`, `datasheet`, `schematic`, `driver`, `pins`, `signal_groups`, `characteristics`, `files`, `version`.

### `GET /api/parts/{part_id}/requirements`

Get required capabilities for a part.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apipartspart_idrequirements-part_id"></a>`part_id` | path | string | required |  |  |

Returns: an object with `part_id`, `requirements`.

### `GET /api/profiles`

List every profile: the profiles that loaded and the ones that did not.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="sequence"></a>`sequence` | query | string |  |  |  |

Returns: an object with `profiles`, `problems`.

### `GET /api/profiles/{profile_id}`

Get a profile by id, with its sequence's steps resolved.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="profile_id"></a>`profile_id` | path | string | required |  |  |

Returns: an object with `id`, `config`, `steps`, `keys`, `version`.

### `GET /api/read`

Read a project file or template.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="path"></a>`path` | query | string | required |  |  |
| <a id="project"></a>`project` | query | string |  |  |  |

Returns: an object with `type`, `name`, `content`, `notes` or an object with `type`, `path`, `contents` or an object with `type`, `path`, `content`.

### `POST /api/save/{entity_type}/{entity_id}`

Create or update an entity (station, part, sequence, fixture, etc.).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="post-apisaveentity_typeentity_id-entity_type"></a>`entity_type` | path | string | required |  |  |
| <a id="entity_id"></a>`entity_id` | path | string | required |  |  |

Body: [SaveRequest](#saverequest).

Returns: an object with `success`, `id`, `path`, `diff`, `version`, `warnings`.

### `GET /api/schema/{yaml_type}`

Get JSON Schema for a TesterKit YAML file type.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="yaml_type"></a>`yaml_type` | path | string | required |  |  |

Returns: an object with `success`, `type`, `schema`.

### `GET /api/sequences`

List every sequence file: the sequences that loaded and the files that did not.

Returns: an object with `sequences`, `problems`.

### `GET /api/sequences/{name}`

Get a sequence by id.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="name"></a>`name` | path | string | required |  |  |

Returns: an object with `id`, `description`, `roles`, `reserve`, `params`, `sweeps`, `limits`, `retry`, `prompts`, `mocks`, `marks`, `auto_answers`, `on_fail`, `on_error`, `timeout_seconds`, `setup`, `steps`, `cleanup`, `version`.

### `GET /api/stations`

List every station file: the stations that loaded and the files that did not.

Returns: an object with `stations`, `problems`.

### `GET /api/stations/{station_id}`

Get a station configuration by ID.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="station_id"></a>`station_id` | path | string | required |  |  |

Returns: an object with `id`, `name`, `base`, `hostname`, `location`, `manufacturer`, `model`, `revision`, `timezone`, `description`, `instruments`, `files`, `version`.

### `GET /api/stations/{station_id}/capabilities`

Get capabilities provided by a station.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apistationsstation_idcapabilities-station_id"></a>`station_id` | path | string | required |  |  |

Returns: an object with `station_id`, `capabilities`.

### `GET /api/validate`

Validate a project file or folder, or the whole project when `path` is left out, as `testerkit validate --json` does.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apivalidate-path"></a>`path` | query | string |  |  |  |
| <a id="get-apivalidate-project"></a>`project` | query | string |  |  |  |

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

Returns: an object with `active_runs`, `count`.

### `GET /api/runs`

List recent test runs, newest first.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="limit"></a>`limit` | query | integer | `50` |  |  |
| <a id="uut_serial_number"></a>`uut_serial_number` | query | string |  |  |  |
| <a id="uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="uut_lot_number"></a>`uut_lot_number` | query | string |  |  |  |
| <a id="get-apiruns-station_definition"></a>`station_definition` | query | string |  |  |  |
| <a id="station_hostname"></a>`station_hostname` | query | string |  |  |  |
| <a id="get-apiruns-test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="outcome"></a>`outcome` | query | object |  |  |  |

Returns: an object with `runs`.

### `POST /api/runs`

Start a new test run.

Body: [LaunchRequest](#launchrequest).

Returns: an object with `run_id`, `status`, `live_url`.

### `GET /api/runs/refused`

List the runs the index could not show, with the reason each was refused.

Returns: an object with `summary`, `runs`.

### `POST /api/runs/refused/try-adding-again`

Re-read every refused run file once and report what happened to each run.

Returns: an object with `added`, `still_not_added`, `no_longer_on_disk`, `runs`.

### `GET /api/runs/{run_id}`

Get a specific test run with steps, instruments, and measurements.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="run_id"></a>`run_id` | path | string | required |  |  |
| <a id="include_incomplete"></a>`include_incomplete` | query | boolean | `false` |  |  |

Returns: [RunView](data-models.md#runview).

### `GET /api/runs/{run_id}/history`

The evidence for why a reading failed: every reading like it, side by side.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idhistory-run_id"></a>`run_id` | path | string | required |  |  |
| <a id="measurement_name"></a>`measurement_name` | query | string |  |  |  |

Returns: an object with `run_id`, `uut_serial_number`, `message`, `never_changed`, `readings`, `overview`, `overview_checks_left_out`, `text`.

### `GET /api/runs/{run_id}/measurements`

Get measurements for a test run.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idmeasurements-run_id"></a>`run_id` | path | string | required |  |  |

Returns: an object with `measurements`.

### `GET /api/runs/{run_id}/ref`

Materialize a measurement-output ref URI to its underlying data.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idref-run_id"></a>`run_id` | path | string | required |  |  |
| <a id="uri"></a>`uri` | query | string | required |  |  |

### `GET /api/runs/{run_id}/status`

Status of any run in the project this server serves, however it was started.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idstatus-run_id"></a>`run_id` | path | string | required |  |  |

Returns: an object with `run_id`, `status`, `outcome`, `message`, `started_at`, `ended_at`, `progress_pct`, `current_step`, `sequence_id`.

### `GET /api/runs/{run_id}/steps`

List steps for a run, ordered by step_index.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idsteps-run_id"></a>`run_id` | path | string | required |  |  |
| <a id="get-apirunsrun_idsteps-include_incomplete"></a>`include_incomplete` | query | boolean | `false` |  |  |

Returns: an object with `steps`.

### `GET /api/runs/{run_id}/steps/tree`

Hierarchical step tree built from `step_path`.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apirunsrun_idstepstree-run_id"></a>`run_id` | path | string | required |  |  |
| <a id="get-apirunsrun_idstepstree-include_incomplete"></a>`include_incomplete` | query | boolean | `false` |  |  |

Returns: an object with `tree`.

## Prompts

See [Answer a prompt](../runs/answer-a-prompt.md).

### `GET /api/dialogs`

List the open dialogs of the project (every run's), optionally of one run or session.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apidialogs-run_id"></a>`run_id` | query | string |  |  |  |
| <a id="session_id"></a>`session_id` | query | string |  |  |  |

Returns: an object with `dialogs`.

### `GET /api/dialogs/{dialog_id}`

Get one open dialog, with its choices and input type.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="dialog_id"></a>`dialog_id` | path | string | required |  |  |

Returns: an object with `id`, `type`, `title`, `message`, `session_id`, `run_id`, `step_name`, `choices`, `input_type`, `agent_answers_allowed`, `suggestions`, `opened_at`.

### `POST /api/dialogs/{dialog_id}/respond`

Offer an answer to an open dialog; the asking run takes the first valid offer.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="post-apidialogsdialog_idrespond-dialog_id"></a>`dialog_id` | path | string | required |  |  |

Body: [DialogRespondRequest](#dialogrespondrequest).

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
| <a id="last_n"></a>`last_n` | query | integer | `50` |  |  |

Returns: an object with `channels`.

### `GET /api/channels/{channel_id}`

Query channel data.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="channel_id"></a>`channel_id` | path | string | required |  |  |
| <a id="get-apichannelschannel_id-session_id"></a>`session_id` | query | string |  |  |  |
| <a id="since"></a>`since` | query | string |  |  |  |
| <a id="until"></a>`until` | query | string |  |  |  |
| <a id="get-apichannelschannel_id-last_n"></a>`last_n` | query | integer |  |  |  |
| <a id="max_points"></a>`max_points` | query | integer |  |  |  |
| <a id="instrument_role"></a>`instrument_role` | query | string |  |  |  |
| <a id="instrument_channel"></a>`instrument_channel` | query | string |  |  |  |
| <a id="uut_pin"></a>`uut_pin` | query | string |  |  |  |
| <a id="site"></a>`site` | query | string |  |  |  |
| <a id="kind"></a>`kind` | query | string |  |  |  |

Returns: an object with `channel_id`, `data` or an object with `channel_id`, `streams`.

### `GET /api/events`

Query events from the event store.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apievents-session_id"></a>`session_id` | query | string |  |  |  |
| <a id="event_type"></a>`event_type` | query | string |  |  |  |
| <a id="role"></a>`role` | query | string |  |  |  |
| <a id="get-apievents-since"></a>`since` | query | string |  |  |  |
| <a id="get-apievents-limit"></a>`limit` | query | integer | `100` |  |  |

Returns: an object with `events`, `count`.

### `GET /api/files`

Serve a FileStore artifact directly by `file://` URI.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apifiles-uri"></a>`uri` | query | string | required |  |  |

### `GET /api/files/catalog`

List FileStore artifacts from the catalog.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apifilescatalog-uri"></a>`uri` | query | string |  |  |  |
| <a id="get-apifilescatalog-session_id"></a>`session_id` | query | string |  |  |  |
| <a id="get-apifilescatalog-run_id"></a>`run_id` | query | string |  |  |  |
| <a id="get-apifilescatalog-limit"></a>`limit` | query | integer | `50` |  |  |

Returns: an object with `files`.

### `GET /api/sessions`

List known sessions.

Returns: an object with `sessions`, `count`.

### `GET /api/sessions/{session_id}`

Get events for a specific session.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apisessionssession_id-session_id"></a>`session_id` | path | string | required |  |  |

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

The measurement identities (step, name, characteristic ID, pin) seen on each part and station, narrowed to `uut_part_number` and `station_hostname` when given.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsmeasurement-identities-uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="get-apimetricsmeasurement-identities-station_hostname"></a>`station_hostname` | query | string |  |  |  |

Returns: an object with `data`.

### `GET /api/metrics/pareto`

Top failure modes.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricspareto-uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="get-apimetricspareto-station_hostname"></a>`station_hostname` | query | string |  |  |  |
| <a id="get-apimetricspareto-uut_lot_number"></a>`uut_lot_number` | query | string |  |  |  |
| <a id="get-apimetricspareto-profile_id"></a>`profile_id` | query | string |  |  |  |
| <a id="get-apimetricspareto-test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="get-apimetricspareto-since"></a>`since` | query | string |  |  |  |
| <a id="get-apimetricspareto-until"></a>`until` | query | string |  |  |  |
| <a id="top_n"></a>`top_n` | query | integer | `10` |  |  |

Returns: an object with `data`.

### `GET /api/metrics/ppk`

Process performance.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsppk-uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="get-apimetricsppk-station_hostname"></a>`station_hostname` | query | string |  |  |  |
| <a id="get-apimetricsppk-uut_lot_number"></a>`uut_lot_number` | query | string |  |  |  |
| <a id="get-apimetricsppk-profile_id"></a>`profile_id` | query | string |  |  |  |
| <a id="get-apimetricsppk-test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="get-apimetricsppk-since"></a>`since` | query | string |  |  |  |
| <a id="get-apimetricsppk-until"></a>`until` | query | string |  |  |  |
| <a id="min_samples"></a>`min_samples` | query | integer | `10` |  |  |

Returns: an object with `data`.

### `GET /api/metrics/retest`

Retest rates.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsretest-uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="get-apimetricsretest-station_hostname"></a>`station_hostname` | query | string |  |  |  |
| <a id="get-apimetricsretest-uut_lot_number"></a>`uut_lot_number` | query | string |  |  |  |
| <a id="get-apimetricsretest-profile_id"></a>`profile_id` | query | string |  |  |  |
| <a id="get-apimetricsretest-test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="get-apimetricsretest-since"></a>`since` | query | string |  |  |  |
| <a id="get-apimetricsretest-until"></a>`until` | query | string |  |  |  |
| <a id="period"></a>`period` | query | string | `day` | `day`, `week`, `month` |  |

Returns: an object with `data`.

### `GET /api/metrics/station-day-label`

The label for the station days of the runs of `uut_part_number` and `station_hostname` (each repeatable, as `?station_hostname=a&station_hostname=b`; each narrows when given) whose station day falls in `since` ..

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricsstation-day-label-uut_part_number"></a>`uut_part_number` | query | list of string |  |  |  |
| <a id="get-apimetricsstation-day-label-station_hostname"></a>`station_hostname` | query | list of string |  |  |  |
| <a id="get-apimetricsstation-day-label-since"></a>`since` | query | string |  |  |  |
| <a id="get-apimetricsstation-day-label-until"></a>`until` | query | string |  |  |  |

Returns: an object with `data`.

### `GET /api/metrics/summary`

Yield summary — FPY, final yield, RTY, DPMO, DPPM per (part, station, phase, period).

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricssummary-uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="get-apimetricssummary-station_hostname"></a>`station_hostname` | query | string |  |  |  |
| <a id="get-apimetricssummary-uut_lot_number"></a>`uut_lot_number` | query | string |  |  |  |
| <a id="get-apimetricssummary-profile_id"></a>`profile_id` | query | string |  |  |  |
| <a id="get-apimetricssummary-test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="get-apimetricssummary-since"></a>`since` | query | string |  |  |  |
| <a id="get-apimetricssummary-until"></a>`until` | query | string |  |  |  |
| <a id="get-apimetricssummary-period"></a>`period` | query | string | `day` | `day`, `week`, `month` |  |

Returns: an object with `data`.

### `GET /api/metrics/time-loss`

Time lost to failures/errors.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricstime-loss-uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="get-apimetricstime-loss-station_hostname"></a>`station_hostname` | query | string |  |  |  |
| <a id="get-apimetricstime-loss-uut_lot_number"></a>`uut_lot_number` | query | string |  |  |  |
| <a id="get-apimetricstime-loss-profile_id"></a>`profile_id` | query | string |  |  |  |
| <a id="get-apimetricstime-loss-test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="get-apimetricstime-loss-since"></a>`since` | query | string |  |  |  |
| <a id="get-apimetricstime-loss-until"></a>`until` | query | string |  |  |  |
| <a id="get-apimetricstime-loss-period"></a>`period` | query | string | `day` | `day`, `week`, `month` |  |

Returns: an object with `data`.

### `GET /api/metrics/trend`

Yield trend.

| Parameter | In | Type | Default | Allowed | Meaning |
|---|---|---|---|---|---|
| <a id="get-apimetricstrend-uut_part_number"></a>`uut_part_number` | query | string |  |  |  |
| <a id="get-apimetricstrend-station_hostname"></a>`station_hostname` | query | string |  |  |  |
| <a id="get-apimetricstrend-uut_lot_number"></a>`uut_lot_number` | query | string |  |  |  |
| <a id="get-apimetricstrend-profile_id"></a>`profile_id` | query | string |  |  |  |
| <a id="get-apimetricstrend-test_phase"></a>`test_phase` | query | string |  |  |  |
| <a id="get-apimetricstrend-since"></a>`since` | query | string |  |  |  |
| <a id="get-apimetricstrend-until"></a>`until` | query | string |  |  |  |
| <a id="get-apimetricstrend-period"></a>`period` | query | string | `day` | `day`, `week`, `month` |  |

Returns: an object with `data`.

## Request bodies

### `DialogRespondRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="answered_by"></a>`answered_by` | `operator` or `agent` | `operator` |  |
| <a id="cancelled"></a>`cancelled` | bool | `false` |  |
| <a id="choice"></a>`choice` | int or None |  |  |
| <a id="confirmed"></a>`confirmed` | bool | `false` |  |
| <a id="value"></a>`value` | str or None |  |  |

### `FieldRef`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="fieldref-name"></a>`name` | str | required | Name of the value. |
| <a id="fieldref-role"></a>`role` | `input` or `output` or `measurement` | required | What the value is: an `input`, an `output` or a `measurement`. |
| <a id="value_type"></a>`value_type` | str or None |  | Type of the value, needed only when one name has values of several types. |

### `InputSetCellsBatchRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="requests"></a>`requests` | list[[InputSetCellsRequest](#inputsetcellsrequest)] | required | Requests that are answered together, in this order. |

### `InputSetCellsRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | str or None |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="include_retried"></a>`include_retried` | bool | `false` | Also gives the attempts that a retry replaced. |
| <a id="input_set_codes"></a>`input_set_codes` | list[str] or None |  | Only these input sets, by their `input_set_code`. |
| <a id="inputsetcellsrequest-measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="sequence_id"></a>`sequence_id` | str or None |  | Only this sequence. |
| <a id="inputsetcellsrequest-since"></a>`since` | date | required | First day of the period, `YYYY-MM-DD`, in the local time of each station. |
| <a id="inputsetcellsrequest-station_hostname"></a>`station_hostname` | str or None |  | Only the station with this computer name. |
| <a id="step_path"></a>`step_path` | str | required | Path of the step that has the measurement, such as `rail/check`. |
| <a id="inputsetcellsrequest-test_phase"></a>`test_phase` | list[str] or None |  | Only these phases; left out, all phases. |
| <a id="inputsetcellsrequest-until"></a>`until` | date or None |  | Last day of the period, `YYYY-MM-DD`, in the local time of each station; left out, up to now. |
| <a id="inputsetcellsrequest-uut_part_number"></a>`uut_part_number` | str or None |  | Only this part number. |
| <a id="inputsetcellsrequest-uut_pin"></a>`uut_pin` | str or None |  | Pin of the measurement; left out, only measurements without one. |

### `InputSetValuesRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="cell"></a>`cell` | object |  | One entry of the answer of `input-set-cells`, in place of the separate filters. |
| <a id="inputsetvaluesrequest-characteristic"></a>`characteristic` | str or None |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="day"></a>`day` | date or None |  | Only this day of the period, `YYYY-MM-DD`. |
| <a id="include"></a>`include` | list[[FieldRef](#fieldref)] or None |  | Inputs and outputs that are added to each reading. |
| <a id="inputsetvaluesrequest-include_retried"></a>`include_retried` | bool | `false` | Also gives the attempts that a retry replaced. |
| <a id="input_set_code"></a>`input_set_code` | str | required | Input set whose readings are wanted, by its `input_set_code`. |
| <a id="inputsetvaluesrequest-input_set_codes"></a>`input_set_codes` | list[str] or None |  | Only these input sets, by their `input_set_code`. |
| <a id="limit_comparator"></a>`limit_comparator` | str or None |  | Only readings that were judged with this comparator. |
| <a id="limit_high"></a>`limit_high` | float or None |  | Only readings that were judged with this upper limit. |
| <a id="limit_low"></a>`limit_low` | float or None |  | Only readings that were judged with this lower limit; when any of the three limit fields is given, one that is left out must be empty in the reading. |
| <a id="inputsetvaluesrequest-measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="inputsetvaluesrequest-outcome"></a>`outcome` | str or None |  | Only readings with this result, such as `failed`. |
| <a id="inputsetvaluesrequest-sequence_id"></a>`sequence_id` | str or None |  | Only this sequence. |
| <a id="inputsetvaluesrequest-since"></a>`since` | date | required | First day of the period, `YYYY-MM-DD`, in the local time of each station. |
| <a id="inputsetvaluesrequest-station_hostname"></a>`station_hostname` | str or None |  | Only the station with this computer name. |
| <a id="inputsetvaluesrequest-step_path"></a>`step_path` | str | required | Path of the step that has the measurement, such as `rail/check`. |
| <a id="inputsetvaluesrequest-test_phase"></a>`test_phase` | list[str] or None |  | Only these phases; left out, all phases. |
| <a id="inputsetvaluesrequest-until"></a>`until` | date or None |  | Last day of the period, `YYYY-MM-DD`, in the local time of each station; left out, up to now. |
| <a id="inputsetvaluesrequest-uut_part_number"></a>`uut_part_number` | str or None |  | Only this part number. |
| <a id="inputsetvaluesrequest-uut_pin"></a>`uut_pin` | str or None |  | Pin of the measurement; left out, only measurements without one. |

### `LaunchRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="auto_confirm"></a>`auto_confirm` | bool | `false` |  |
| <a id="fixture_definition"></a>`fixture_definition` | str or None |  |  |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | str or None |  |  |
| <a id="inline_profile"></a>`inline_profile` | [profile keys](profile-file.md#profile-keys) or None |  |  |
| <a id="inline_sequence"></a>`inline_sequence` | [sequence keys](sequence-file.md#sequence-keys) or None |  |  |
| <a id="inputs"></a>`inputs` | dict[str, str] or None |  |  |
| <a id="keyword"></a>`keyword` | str or None |  |  |
| <a id="mock_instruments"></a>`mock_instruments` | bool or None |  |  |
| <a id="no_sequence"></a>`no_sequence` | bool | `false` |  |
| <a id="no_test_profile"></a>`no_test_profile` | bool | `false` |  |
| <a id="operator_id"></a>`operator_id` | str or None |  |  |
| <a id="rehearse"></a>`rehearse` | bool | `false` |  |
| <a id="launchrequest-sequence"></a>`sequence` | str or None |  |  |
| <a id="launchrequest-site"></a>`site` | str or None |  |  |
| <a id="started_by"></a>`started_by` | `operator` or `agent` | `operator` |  |
| <a id="launchrequest-station_definition"></a>`station_definition` | str or None |  |  |
| <a id="station_serial_number"></a>`station_serial_number` | str or None |  |  |
| <a id="test_path"></a>`test_path` | str or list[str] or None |  |  |
| <a id="launchrequest-test_phase"></a>`test_phase` | str or None |  |  |
| <a id="test_profile"></a>`test_profile` | str or None |  |  |
| <a id="launchrequest-uut_lot_number"></a>`uut_lot_number` | str or None |  |  |
| <a id="launchrequest-uut_part_number"></a>`uut_part_number` | str or None |  |  |
| <a id="uut_revision"></a>`uut_revision` | str or None |  |  |
| <a id="launchrequest-uut_serial_number"></a>`uut_serial_number` | str or None |  |  |
| <a id="uut_serial_numbers"></a>`uut_serial_numbers` | dict[str, str] or None |  |  |

### `MeasurementIdentity`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="measurementidentity-characteristic"></a>`characteristic` | str or None |  | Characteristic of the measurement; left out, only measurements without one. |
| <a id="measurementidentity-measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="measurementidentity-step_path"></a>`step_path` | str | required | Path of the step that has the measurement, such as `rail/check`. |
| <a id="measurementidentity-uut_pin"></a>`uut_pin` | str or None |  | Pin of the measurement; left out, only measurements without one. |

### `NewRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="newrequest-id"></a>`id` | str or None |  |  |
| <a id="newrequest-project"></a>`project` | str or None |  |  |
| <a id="template"></a>`template` | str | required |  |

### `SaveRequest`

See [Launch requests](../runs/launch-requests.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="content"></a>`content` | dict[str, Any] | required |  |
| <a id="preview"></a>`preview` | bool | `false` |  |
| <a id="saverequest-project"></a>`project` | str or None |  |  |
| <a id="version"></a>`version` | str or None |  |  |

## Errors

See [Launch requests](../runs/launch-requests.md).

| Status | When |
|---|---|
| <a id="400"></a>`400` | a query parameter the route does not take |
| <a id="404"></a>`404` | what the request addresses does not exist |
| <a id="422"></a>`422` | the request is understood and its content cannot be used, or a definition file did not load |
| <a id="500"></a>`500` | an unexpected failure |
| <a id="503"></a>`503` | a launch that could not be started |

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
<!-- GENERATED:http-api:end -->
