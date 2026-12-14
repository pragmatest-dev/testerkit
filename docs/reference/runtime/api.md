# API reference

TesterKit exposes two equivalent surfaces over the same Python code:

1. **HTTP API** at `http://localhost:8000/api/*` when `testerkit serve` is running. Use from any HTTP client.
2. **MCP server** for AI agents (Claude Code, Cursor, Cline, etc.). Use the [Model Context Protocol](https://modelcontextprotocol.io/) over stdio.

The MCP tools are thin wrappers around the same Python functions that back the HTTP routes; behavior is identical.

## Live API explorer

When `testerkit serve` is running, the HTTP API exposes three
introspection endpoints. They live under `/api/*` (not at FastAPI's
usual top-level paths — the top-level `/docs` route is the in-app
documentation viewer) and reflect the current `testerkit` build on
the bench:

| URL | What it serves |
|---|---|
| <http://localhost:8000/api/openapi.json> | The raw OpenAPI 3 schema (JSON). Feed it to your favorite client generator (`openapi-typescript-codegen`, `openapi-python-client`, etc.) to produce typed clients. |
| <http://localhost:8000/api/docs> | Swagger UI — an interactive request-builder. Pick a route, fill in parameters, click Execute, see the actual response from the running server. Best for "what does this endpoint return on my bench". |
| <http://localhost:8000/api/redoc> | ReDoc — a single-page reference rendering of the same schema with nested response models expanded. Best for "I just want to read the whole API". |

The schema is generated from the same FastAPI route signatures and
Pydantic response models that the route tables below document — so
the Swagger / ReDoc views are always in sync with the actual
deployed code. No build step.

For setup details (how to start the server, how to register the
MCP equivalent), see the [`testerkit serve`](../cli.md#testerkit-serve) CLI
reference.

## Generated tables

The route and tool tables below are generated from source —
`src/testerkit/api/app.py` for the HTTP routes and
`src/testerkit/mcp/server.py` for the MCP tools. To regenerate after
touching either, run:

```bash
uv run python scripts/generate_reference_docs.py api
```

The pre-commit hook runs the same generator in `--check` mode, so source / docs drift fails the commit.

## MCP server

For AI agents (Claude Code, Cursor, Cline, etc.) over stdio. The MCP tools wrap the same Python functions that back the HTTP routes; behavior is identical.

### Setup

```bash
testerkit setup claude-code     # Claude Code
testerkit setup claude-desktop  # Claude Desktop
testerkit setup copilot         # GitHub Copilot
testerkit setup cursor          # Cursor
testerkit setup cline           # Cline (VS Code)
testerkit mcp serve             # Manual stdio server (auto-launched by the setup commands)
```

### Tools

All tools are prefixed `testerkit_`. Each tool's parameter shape and full docstring is also available via the MCP `tools/list` protocol method; the table below summarizes.

<!-- GENERATED:api-mcp-tools:start -->
| Tool | Parameters | Summary |
|---|---|---|
| `testerkit_channels` | `channel_id`, `session_id`, `last_n`, `max_points`, `project`, `instrument_role`, `instrument_channel`, `uut_pin`, `site` | Query channel data from the streaming channel store. |
| `testerkit_dialogs` | `action`, `dialog_id`, `run_id`, `session_id`, `confirmed`, `choice`, `value`, `cancelled`, `answered_by`, `project` | The operator questions waiting in the project: read them, answer them. |
| `testerkit_discover` | `protocols` | Scan for connected instruments across all protocols. |
| `testerkit_events` | `session_id`, `event_type`, `role`, `since`, `limit`, `project` | Query events from the event store. |
| `testerkit_files` | `uri`, `session_id`, `run_id`, `limit`, `project` | List FileStore artifacts (blobs, waveforms, streaming captures). |
| `testerkit_input_set_cells` | `step_path`, `measurement_name`, `since`, `until`, `characteristic`, `uut_pin`, `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id`, `input_set_codes`, `include_retried`, `project` | Cells of one measurement over a window of station days (each station's local calendar date; ``since`` and ``until`` are those dates, passed through unconverted). |
| `testerkit_input_set_days` | `step_path`, `measurement_name`, `since`, `until`, `characteristic`, `uut_pin`, `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id`, `input_set_codes`, `include_retried`, `project` | The cells of ``testerkit_input_set_cells`` one station day at a time, oldest first. |
| `testerkit_input_set_values` | `step_path`, `measurement_name`, `since`, `input_set_code`, `until`, `day`, `characteristic`, `uut_pin`, `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id`, `include_retried`, `include`, `outcome`, `limit_low`, `limit_high`, `limit_comparator`, `cell`, `project` | Raw measurement rows of one cell, from a ``testerkit_input_set_cells`` row. |
| `testerkit_input_sets` | `step_path`, `measurement_name`, `characteristic`, `uut_pin`, `project` | The input sets seen on one measurement. |
| `testerkit_match` | `part_definition`, `station_definition`, `fixture_definition`, `requirements`, `project` | Check compatibility between parts, stations, and fixtures. |
| `testerkit_measurement_find` | `name_contains`, `measurement_name`, `step_path`, `uut_part_number`, `station_hostname`, `cursor`, `limit`, `project` | Find measurements by name. Start here: what measurements exist, on which part? |
| `testerkit_measurement_identities` | `uut_part_number`, `station_hostname`, `measurement_name`, `step_path`, `name_contains`, `cursor`, `limit`, `project` | The measurement identities (step, name, characteristic ID, pin) seen on each part and station, narrowed (AND) to the filters given; one page (default 50, at most 100). |
| `testerkit_measurement_rows` | `since`, `measurement_name`, `step_path`, `characteristic`, `uut_pin`, `uut_part_number`, `station_hostname`, `until`, `day`, `test_phase`, `sequence_id`, `include_retried`, `include`, `outcome`, `limit_low`, `limit_high`, `limit_comparator`, `input_set_code`, `where`, `cell`, `cursor`, `limit`, `project` | The raw readings behind a measurement's input sets, one page at a time. |
| `testerkit_measurement_view` | `measurement_name`, `since`, `step_path`, `characteristic`, `uut_pin`, `uut_part_number`, `station_hostname`, `until`, `test_phase`, `sequence_id`, `include_retried`, `input_set_codes`, `where`, `by`, `offset`, `project` | Summarize one measurement over a window of station days, sized for an agent. |
| `testerkit_metrics` | `action`, `uut_part_number`, `station_hostname`, `test_phase`, `since`, `until`, `period`, `top_n`, `min_samples`, `project`, `uut_lot_number` | Query manufacturing-test analytics (DuckDB SQL aggregated from parquet rows). |
| `testerkit_open` | `type`, `id`, `base_url` | Get URL to view/edit an entity in the browser UI. |
| `testerkit_project` | `action`, `type`, `id`, `path`, `content`, `create`, `scaffold`, `project`, `test_phase`, `sequence`, `template` | Unified TesterKit operations: init, list, get, save, read, new, validate. |
| `testerkit_run` | `project`, `uut_part_number`, `uut_revision`, `uut_serial_number`, `uut_serial_numbers`, `uut_lot_number`, `station_definition`, `station_serial_number`, `fixture_definition`, `fixture_serial_number`, `site`, `test_path`, `sequence`, `no_sequence`, `test_profile`, `no_test_profile`, `test_phase`, `operator_id`, `mock_instruments`, `auto_confirm`, `inputs` | Start a run and return at once with `{run_id, status}`. |
| `testerkit_run_status` | `run_id`, `project` | Status of any run in the project, however it was started (this server, `testerkit serve`, a terminal, CI), read from the event log: `status` (pending, running or ended, derived from the rest), `outcome` (passed, failed, skipped, errored, terminated, aborted or done; empty while the run is going), `message` (why a run that could not finish ended), `started_at`, `ended_at`, `progress_pct`, `current_step`. A run whose unit failed is ended with outcome `failed`; a run that could not finish is ended with outcome `errored`; a run whose process died is ended with outcome `aborted`. |
| `testerkit_runs` | `action`, `run_id`, `limit`, `project` | Query the runs table — denormalized run-level summaries. |
| `testerkit_schema` | `yaml_type` | Get JSON Schema for a TesterKit YAML file type. |
| `testerkit_sessions` | `project` | List known sessions with metadata. |
| `testerkit_station_day_label` | `uut_part_number`, `station_hostname`, `since`, `until`, `project` | The label for the station days of the runs of ``uut_part_number`` and ``station_hostname``. |
| `testerkit_steps` | `run_id`, `action`, `project` | Query the steps table for one run. |
<!-- GENERATED:api-mcp-tools:end -->

For per-tool parameter detail and worked examples, see [how-to/mcp-integration.md](../../how-to/overview/mcp-integration.md).

### Prompts

Prompts are reusable instruction templates an agent can fetch via the MCP `prompts/get` protocol method. Registered with `@mcp.prompt(name=...)` in `create_mcp_server()`.

<!-- GENERATED:api-mcp-prompts:start -->
| Prompt | Arguments | Summary |
|---|---|---|
| `datasheet-to-test` | — | Get the full datasheet-to-test workflow guide. |
<!-- GENERATED:api-mcp-prompts:end -->

## HTTP API

For any HTTP client.

### Setup

```bash
testerkit serve                 # API at http://localhost:8000/api/
testerkit serve --reload        # Dev mode with auto-reload
```

> **Running `testerkit serve` locally?** The interactive OpenAPI explorer at <http://localhost:8000/api/docs> (Swagger UI) is richer than the table below — full request/response schemas, validation rules, and a "Try it out" button that executes calls from the browser. ReDoc at <http://localhost:8000/api/redoc> and raw spec at <http://localhost:8000/api/openapi.json> for codegen.

Every route is mounted under the `/api/` prefix. Field shapes for request / response models live in [models.md](../data/models.md); query parameter detail is in the per-handler source.

<!-- GENERATED:api-http-routes:start -->
### Runs

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/runs` | `RunsListResponse` | List recent test runs. |
| `GET` | `/api/runs/{run_id}` | `RunView` | Get a specific test run with steps, instruments, and measurements. |
| `GET` | `/api/runs/{run_id}/measurements` | `MeasurementsListResponse` | Get measurements for a test run. |
| `GET` | `/api/runs/{run_id}/steps` | `StepsListResponse` | List steps for a run, ordered by step_index. |
| `GET` | `/api/runs/{run_id}/steps/tree` | `StepsTreeResponse` | Hierarchical step tree built from ``step_path``. |
| `GET` | `/api/runs/{run_id}/ref` | — | Materialize a measurement-output ref URI to its underlying data. |
| `POST` | `/api/runs` | `RunLaunchResponse` | Start a new test run. |
| `GET` | `/api/runs/{run_id}/status` | `RunStatus` | Status of any run in the project this server serves, however it was started. |

### Active runs

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/active` | `ActiveRunsResponse` | List currently running tests. |

### Dialogs

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/dialogs` | `DialogsListResponse` | List the open dialogs of the project (every run's), optionally of one run or session. |
| `GET` | `/api/dialogs/{dialog_id}` | `OpenDialog` | Get one open dialog, with its choices and input type. |
| `POST` | `/api/dialogs/{dialog_id}/respond` | `DialogRespondAck` | Offer an answer to an open dialog; the asking run takes the first valid offer. |

### Events & sessions

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/events` | `GenericObjectResponse` | Query events from the event store. |
| `GET` | `/api/sessions` | `GenericObjectResponse` | List known sessions. |
| `GET` | `/api/sessions/{session_id}` | `GenericObjectResponse` | Get events for a specific session. |

### Channels

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/channels` | `GenericObjectResponse` | List known channels from the channel registry. |
| `GET` | `/api/channels/_recent` | `GenericObjectResponse` | Channel registry + recent samples per channel. |
| `GET` | `/api/channels/{channel_id}` | `GenericObjectResponse` | Query channel data. |

### Parts

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/parts` | `PartsListResponse` | List every part file: the parts that loaded and the files that did not. |
| `GET` | `/api/parts/{part_id}` | `PartResponse` | Get a part specification by ID. |
| `GET` | `/api/parts/{part_id}/requirements` | `PartRequirementsResponse` | Get required capabilities for a part. |

### Stations

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/stations` | `StationsListResponse` | List every station file: the stations that loaded and the files that did not. |
| `GET` | `/api/stations/{station_id}` | `StationResponse` | Get a station configuration by ID. |
| `GET` | `/api/stations/{station_id}/capabilities` | `StationCapabilitiesResponse` | Get capabilities provided by a station. |

### Capability matching

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/match` | `MatchSingleResponse` \| `MatchAllResponse` | Match part requirements to station capabilities. |

### Instruments

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/instruments` | `InstrumentsListResponse` | List every instrument definition: those that loaded and the files that did not. |
| `GET` | `/api/instruments/types` | `InstrumentTypesResponse` | List distinct instrument ``type`` values present in the catalog. |
| `GET` | `/api/instruments/{id}` | `InstrumentResponse` | Get an instrument definition by type or ID. |

### Metrics

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/metrics/summary` | `MetricsResponse` | Yield summary — FPY, final yield, RTY, DPMO, DPPM per (part, station, phase, period). |
| `GET` | `/api/metrics/pareto` | `MetricsResponse` | Top failure modes (DuckDB SQL). |
| `GET` | `/api/metrics/ppk` | `MetricsResponse` | Process performance (DuckDB SQL). |
| `GET` | `/api/metrics/trend` | `MetricsResponse` | Yield trend (DuckDB SQL). |
| `GET` | `/api/metrics/retest` | `MetricsResponse` | Retest rates (DuckDB SQL). |
| `POST` | `/api/metrics/input-set-cells` | `InputSetCellsResponse` | Cells of one measurement identity over a window of station days (final attempts only unless ``include_retried``): one row per input set, scope, outcome, attempt and limit set, from the local measurements day summary. A station day is the local calendar date at the station that ran it; ``since`` and ``until`` are those dates, passed through unconverted. ``input_set_codes`` keeps only those input sets. Past the cell limit (``TESTERKIT_MEASUREMENTS_CELL_LIMIT``, 5,000 by default) the request is refused with a 422, never answered with a partial set: narrow it. |
| `POST` | `/api/metrics/input-set-cells/batch` | `InputSetCellsBatchResponse` | Several ``/metrics/input-set-cells`` requests in one call: ``{"requests": [...]}``, answered as ``{"data": [...]}`` with one element per request in the same order, each exactly the single route's response. A batch holds at most the batch limit (``TESTERKIT_MEASUREMENTS_BATCH_LIMIT``, 150 by default) requests, checked before any query (a 422 otherwise). The cell limit applies to each request; one request over it refuses the whole call (422), never a partial answer. |
| `POST` | `/api/metrics/input-set-days` | `InputSetDaysResponse` | The cells of ``/metrics/input-set-cells`` one station day at a time (same request and filters, no cross-day fold), oldest day first: a cell's trend is its rows across the days. ``input_set_codes`` is required, one to the trend limit (``TESTERKIT_MEASUREMENTS_TREND_LIMIT``, 10 by default) entries (a 422 otherwise). That bounds the input sets, not the rows (a day row is one per input set, part, station, phase, sequence, outcome, attempt, limit set and day), so past the cell limit in rows the request is refused too (a 422, never a partial answer). |
| `POST` | `/api/metrics/input-sets` | `InputSetsResponse` | The input sets seen on one measurement identity: each one's ``input_set_code`` (as a cell carries it) and its full canonical set, a JSON list of input entries. |
| `GET` | `/api/metrics/measurement-identities` | `MeasurementIdentitiesResponse` | The measurement identities (step, name, characteristic ID, pin) seen on each part and station, narrowed (AND) to ``uut_part_number``, ``station_hostname``, ``measurement_name`` and ``step_path`` (each exact) and ``name_contains`` (a case-insensitive substring of the step path or the measurement name) when given. A page of ``limit`` (50 by default, at most 100; a larger value is clamped and the answer's ``limit`` says so) after ``cursor``, with the ``total`` and, when more remain, an opaque ``next_cursor`` (pass it back as ``cursor``) and a ``hint`` to narrow down. The empty text for ``uut_part_number`` or ``station_hostname`` matches identities seen with none. |
| `POST` | `/api/metrics/measurement-view` | `MeasurementViewResponse` | One measurement named by ``measurement_name`` (plus ``step_path``, ``characteristic``, ``uut_pin`` when the name is shared; an ambiguous or unknown name is a 422 listing the candidates) summarized for an agent: totals, then the worst conditions (``by="condition"``, ``offset`` pages them) or the days (``by="day"``; weeks over 120 days), at most about 16 KB. ``where`` chooses input sets by value. |
| `POST` | `/api/metrics/measurement-rows` | `MeasurementRowsResult` | The raw readings of the input sets named by ``where``, ``input_set_code`` or ``cell`` for one measurement named as in ``/metrics/measurement-view``, one page (``limit``: 50 by default, at most 100, a larger value is clamped) after ``cursor``, with the ``total`` and, when more remain, an opaque ``next_cursor`` (pass it back as ``cursor``) and a ``hint`` to narrow down. |
| `GET` | `/api/metrics/station-day-label` | `StationDayLabelResponse` | The label for the station days of the runs of ``uut_part_number`` and ``station_hostname`` (each repeatable, as ``?station_hostname=a&station_hostname=b``; each narrows when given) whose station day falls in ``since`` .. ``until`` (``YYYY-MM-DD``, inclusive, station days like the view's window): ``Day (station time, America/Los_Angeles)`` for one zone name, ``Day (station time, UTC−07:00)`` for one offset and no name, ``Day (station time)`` for offsets that differ across a DST change, ``Day (each station's local time)`` for several zones, and ``UTC day`` when none of the runs recorded an offset. When only some runs recorded one, ``; older runs in UTC`` ends the parenthesis (``Day (station time, America/Los_Angeles; older runs in UTC)``). |
| `POST` | `/api/metrics/input-set-values` | `InputSetValuesResponse` | Raw measurement rows of one cell: its ``input_set_code``, ``outcome`` and limit set (``limit_low`` / ``limit_high`` / ``limit_comparator``, matched exactly, null included) over the window or, with ``day``, one station day of it. Final attempts only unless ``include_retried``; each row says whether it is ``final`` or ``retried``. ``include`` (``{role, name}`` objects, role ``input`` or ``output``) adds those values of each row's vector to its ``inputs`` / ``outputs``. Give ``cell`` (a cells row as returned) instead of the separate filters to match every key field of that cell exactly, including its attempt. ``input_set_codes`` is not accepted here: name one ``input_set_code``. |
| `GET` | `/api/metrics/time-loss` | `MetricsResponse` | Time lost to failures/errors (DuckDB SQL). |

### MCP-parity tools

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/discover` | `GenericObjectResponse` | Scan for connected instruments across all protocols. |
| `GET` | `/api/open` | `GenericObjectResponse` | Get URL to view/edit an entity in the browser UI. |
| `GET` | `/api/schema/{yaml_type}` | `GenericObjectResponse` | Get JSON Schema for a TesterKit YAML file type. |
| `POST` | `/api/save/{entity_type}/{entity_id}` | `GenericObjectResponse` | Create or update an entity (station, part, sequence, fixture, etc.). |
| `GET` | `/api/read` | `GenericObjectResponse` | Read a project file or template. |
| `GET` | `/api/enum/{abbrev}` | `GenericObjectResponse` | Resolve a datasheet abbreviation to its MeasurementFunction enum value(s). |
| `GET` | `/api/enum-reference` | `GenericObjectResponse` | Get the full abbreviation-to-enum reference table as markdown. |

### API discovery

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/openapi.json` | `dict` | OpenAPI 3.0 schema for the TesterKit HTTP API. |
| `GET` | `/api/docs` | — | Swagger UI live API explorer (mounted under `/api/` to avoid colliding with NiceGUI's `/docs` Diátaxis browser). |
| `GET` | `/api/redoc` | — | ReDoc rendering of the OpenAPI schema. |

### Other

| Method | Path | Response model | Summary |
|---|---|---|---|
| `GET` | `/api/files/catalog` | `GenericObjectResponse` | List FileStore artifacts from the catalog (MCP-parity with ``testerkit_files``). |
| `GET` | `/api/files` | — | Serve a FileStore artifact directly by ``file://`` URI. |
| `GET` | `/api/sequences` | `SequencesListResponse` | List every sequence file: the sequences that loaded and the files that did not. |
| `GET` | `/api/sequences/{name}` | `SequenceResponse` | Get a sequence by id. |
| `GET` | `/api/fixtures` | `FixturesListResponse` | List every fixture file: the fixtures that loaded and the files that did not. |
| `GET` | `/api/fixtures/{fixture_id}` | `FixtureResponse` | Get a fixture by id. |
| `GET` | `/api/profiles` | `ProfilesListResponse` | List every profile: the profiles that loaded and the ones that did not. |
| `GET` | `/api/profiles/{profile_id}` | `ProfileDetail` | Get a profile by id, with its sequence's steps resolved. |
| `GET` | `/api/assets` | `AssetsResponse` | List asset records (physical copies of instruments, fixtures, stations) and those that did not load. |
| `GET` | `/api/assets/{asset_id}` | `AssetRow` | Get an asset by file name, or by serial number when only one asset has it. |
| `POST` | `/api/new/{entity_type}` | `GenericObjectResponse` | Create an entity from a shipped template (an instrument definition). |
| `GET` | `/api/validate` | `GenericObjectResponse` | Validate a project file or folder, as ``testerkit validate --json`` does. |
<!-- GENERATED:api-http-routes:end -->

### Response format

All JSON responses use camelCase for envelope fields (`runs`, `events`, `metrics`) and snake_case for record fields (which match the Pydantic model field names — see [models.md](../data/models.md)). Errors are RFC 9457 `application/problem+json` objects:

```json
{"type": "about:blank", "title": "Not Found", "status": 404, "detail": "Part 'tps54302' not found"}
```

The `status` member repeats the HTTP status code, which carries the category (`400` request not understood, `404` not found, `422` a value that cannot be used, `500` server error). An error that carries helper data has a TesterKit `type` that defines the extra members and names them in `detail` too: `not-found` defines `suggestions` and `searched`; `definition-not-loaded` defines `problems`; `request-not-valid` (a malformed request or a save whose content fails the schema, status 422) defines `errors`, a list of `{pointer, detail}` with a JSON Pointer to the field; a wrong query parameter is an entry `{parameter, detail}` that names the parameter instead. A request body with a field the endpoint does not take is a `request-not-valid` error too, with a pointer to the unknown field. A save that cannot be written because a test has no `code` is a `request-not-valid` error with the pointer `#/content/code`. Only routes under `/api/` answer with these objects; the operator UI pages keep their own error pages. The MCP tools return the same object, marked as a tool error.

A definition body (station, fixture, part, instrument), from a single fetch or as a row of the list, has the merged values and no `base`; `files` names the files merged — the definition first, then each base — with paths relative to `files.relative_to`.

### Authentication

No authentication for the local-only `testerkit serve` deployment. If you expose the API beyond localhost, put it behind a reverse proxy that handles auth.

## See also

- [how-to/mcp-integration.md](../../how-to/overview/mcp-integration.md) — agent setup walkthrough + per-tool examples
- [reference/event-types.md](../data/event-types.md) — event payload shapes consumed by `/api/events` and `testerkit_events`
- [reference/models.md](../data/models.md) — full Pydantic model surface (response_model targets)
- [reference/cli.md](../cli.md) — `testerkit serve`, `testerkit setup`, `testerkit mcp serve` CLI flags
- [concepts/data-stores.md](../../concepts/data/data-stores.md) — what `/api/events`, `/api/runs`, `/api/channels` each read from
