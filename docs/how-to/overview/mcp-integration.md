# AI-assisted test development via MCP

TesterKit exposes a [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) server whose tools expose run/query/authoring actions to AI assistants. The platform does **not** call LLMs itself — it only exposes tools that an AI agent drives.

This page is the operational how-to: registering TesterKit with each supported AI client. For motivation see [concepts/why-ai-integration](../../concepts/overview/ai-integration.md); for the end-to-end workflow walkthrough — now the `testerkit-datasheets` skill's pipeline — see [datasheet-to-test](../catalog/datasheet-to-test.md); for the full inventory of the 12 Agent Skills see [reference/skills](../../reference/overview/skills.md). Per-tool MCP reference: [api.md → MCP tools](../../reference/runtime/api.md#tools).

> **CLI as a peer surface.** Any agent with a terminal — Claude Code with Bash, Cursor with terminal, the GitHub Copilot CLI — can drive TesterKit through `testerkit …` commands instead of (or alongside) MCP. The CLI surface mirrors most of the MCP tools (`testerkit runs`, `testerkit show`, `testerkit discover`, `testerkit metrics`, `testerkit schema`, `testerkit validate`, …). See [reference/cli](../../reference/cli.md). This page is for AI clients that speak MCP natively.

> **Prerequisites.** `testerkit` installed and on `$PATH` (`pip install testerkit` — distribution `testerkit`, import `testerkit`). One of the supported AI clients listed below — Claude Code, Claude Desktop, OpenAI Codex, GitHub Copilot, Cursor, or Cline. A working project directory (`testerkit init` to scaffold one). For `testerkit_run`, a station configured in `stations/` — note `testerkit_run` always executes in mock mode (see below).

## Setup

`testerkit setup <client>` writes the right MCP config file for each supported client. All `testerkit setup <client>` commands accept `--print-only` to show the config that would be written without modifying anything on disk.

| Client | Command | What gets written |
|---|---|---|
| Claude Code (CLI) | `testerkit setup claude-code` | Registers the MCP server via `claude mcp add testerkit`, projects the 12 Agent Skills into `.claude/skills/`, and creates / updates `./CLAUDE.md` |
| Claude Desktop | `testerkit setup claude-desktop` | Builds a `testerkit.mcpb` Desktop Extension bundle on the user's Desktop (zip) for double-click install — skills ship bundled inside the `.mcpb` as reference material, not a loose skills directory. Use `--legacy` to write `~/.config/Claude/claude_desktop_config.json` directly instead. |
| OpenAI Codex | `testerkit setup codex` | Projects the 12 Agent Skills into `.agents/skills/`, creates / updates `./AGENTS.md`, and prints the MCP server entry for `~/.codex/config.toml` (Codex's home config — TesterKit doesn't write another tool's home config) |
| GitHub Copilot Chat | `testerkit setup copilot` | Project-local `.vscode/mcp.json`, projects the 12 Agent Skills into `.github/skills/`, and creates / updates `.github/copilot-instructions.md` plus `./AGENTS.md` |
| Cursor | `testerkit setup cursor` | Project-local `.cursor/mcp.json`, projects the 12 Agent Skills into `.cursor/skills/`, and creates / updates `./AGENTS.md` |
| Cline (VS Code) | `testerkit setup cline` | `cline_mcp_settings.json` in VS Code User settings (`~/.config/Code/User/` on Linux, `~/Library/Application Support/Code/User/` on macOS, `~/AppData/Roaming/Code/User/` on Windows) — MCP-only, no skills directory |
| Anything else | `testerkit mcp serve` directly | You configure your AI client manually |

All four native-skills clients (Claude Code, Codex, Cursor, Copilot) read `SKILL.md` directly from their skills path — no per-tool adapter or reformatting. See [reference/skills](../../reference/overview/skills.md) for the full skill inventory and the single-source design behind `SKILL.md`.

After running any setup command, restart the client to pick up the new MCP server. To confirm it registered, ask the assistant to list its tools (or open the client's MCP panel) — the `testerkit_*` tools should appear. If they don't, the client didn't load the server: re-run the setup command, restart the client again, and confirm the config file from the table above was written.

If the `claude` CLI isn't on `$PATH`, `testerkit setup claude-code` prints the manual `claude mcp add …` command for you to run instead of registering automatically. For the VS Code clients, run with `--print-only` first to preview the exact `.vscode/mcp.json` / `.cursor/mcp.json` it will write.

To print the exact command TesterKit registers (for a manual setup):

```bash
testerkit setup show
```

For the manual path (any client that doesn't have a `testerkit setup` subcommand), start the server with:

```bash
testerkit mcp serve
# command: testerkit
# args: ["mcp", "serve"]
# transport: stdio
```

Add a server entry to your AI client's MCP config pointing at the above. See `testerkit setup claude-desktop --print-only` for a working example you can adapt.

## The MCP tools

| Tool | Purpose | Detail |
|---|---|---|
| `testerkit_project` | Unified CRUD: init, list, get, save, read | [details below](#testerkit_project) |
| `testerkit_discover` | Scan for connected instruments across all registered protocols (VISA, NI, serial, …) | Returns the list of resources reachable on this host |
| `testerkit_match` | Find compatible instruments and stations | Two modes: requirements (catalog recommendation) and part (compatibility check; returns the same object as `GET /api/match`: every station's coverage, or one station's row plus `compatible` and `matches`) |
| `testerkit_run` | Run a sequence or test file via pytest, return exit summary | [details below](#testerkit_run) |
| `testerkit_open` | Get a browser URL for the operator UI | Allowed `type`: `part`, `station`, `run`, `fixture` |
| `testerkit_schema` | Get the JSON Schema for a YAML type | For AI clients that want to validate before saving |
| `testerkit_events` | Query the event store | Filter by session / event type |
| `testerkit_sessions` | List sessions with metadata | Each session = one `connect()` lifetime or pytest run |
| `testerkit_channels` | Query channel data from the streaming store | For waveform / time-series readouts referenced by events |
| `testerkit_files` | List FileStore artifacts (blobs, waveforms, streaming captures) | Each row carries its `file://` URI, name, format, session / run id, created_at |
| `testerkit_metrics` | Compute yield / Pareto / Ppk / retest / time-loss | Aggregations over a date range |
| `testerkit_measurement_identities` | List the measurements seen on each part and station | One row per measurement, part and station; optional `uut_part_number` (a part number) and `station_hostname` (a station hostname) narrow the list; [details below](#reading-a-measurement-by-test-condition) |
| `testerkit_input_sets` | List the input sets of one measurement | Returns each set's `input_set_code` and its full set as JSON text |
| `testerkit_input_set_cells` | Summarize one measurement by test condition over a window of station days | Returns one cell per input set, part, station, phase, outcome, attempt and limit set, with `row_count`, `n`, `mean`, `vmin` and `vmax` |
| `testerkit_input_set_days` | Return the same cells one station day at a time | Takes the arguments of `testerkit_input_set_cells`; a cell's trend is its rows across the days |
| `testerkit_station_day_label` | Return the label for the station days of a part or station | Returns `data.label`, for example `Day (station time, America/Los_Angeles)`, or `UTC day` when no run recorded an offset; optional `part`, `station`, `since` and `until` narrow it; [details below](#station-days-and-the-day-label) |
| `testerkit_input_set_values` | Return the raw readings behind one cell | Takes a cell row from `testerkit_input_set_cells` as `cell`; optional `include` adds the vector's input or output values to each row |
| `testerkit_runs` | Query the runs view (filtered, paginated) | Same data the operator-UI runs list reads |
| `testerkit_steps` | Query the steps view (one row per step execution) | Step-level rollup with outcome and timing |

For each tool's full parameter list and return shape, see [`api.md`](../../reference/runtime/api.md#tools).

### Reading a measurement by test condition

Five calls answer "how does this measurement behave at each test condition, and which readings are behind that number?" In order of use: `testerkit_measurement_identities` finds the measurement, `testerkit_input_sets` decodes an input set, `testerkit_input_set_cells` and `testerkit_input_set_days` summarize the measurement, and `testerkit_input_set_values` returns the readings behind one cell.

- **Input set**: the input values a measurement was recorded at, such as `vin=5 V, load=1 A`, taken from the vector it ran in (see [vector expansion](../execution/vector-expansion.md)). Each set has a short `input_set_code`.
- **Limit set**: the measurement's `limit_low`, `limit_high` and `limit_comparator` (see [limits](../execution/limits.md)).
- **Station day**: the calendar date of a run's start at the station that ran it, from the UTC offset the run recorded when it started. A run that crosses local midnight stays on its start day. A run recorded without an offset (before TesterKit stored one) counts on its UTC date. See [station time](../../concepts/data/sessions.md#station-time) and [station days](../../reference/operator-ui/measurements.md#station-days); the zone comes from the machine's clock unless the station sets [`timezone:`](../configuration/configuring-stations.md#setting-the-stations-time-zone).
- **Cell**: an input set split further by part (`uut_part_number`), station (`station_hostname`), test phase (`test_phase`), outcome (`measurement_outcome`), attempt (`final`, or `retried` for a superseded attempt) and limit set. One input set with two parts, or two limit sets, is two or more cells. Its statistics are `row_count` (every row in the cell), `n` (the rows that hold a value), `mean`, `m2` (the sum of squared deviations from the mean) and `vmin` / `vmax`. See [`MeasurementsQuery.input_set_cells`](../../reference/data/query-api.md#measurementsquery-input_set_cells).

Two read-only calls tell you what to ask the others, and neither takes a time window:

- `testerkit_measurement_identities` takes optional `uut_part_number` and `station_hostname` and returns one row per measurement, part and station it was seen on. They match the run columns of the same names, exactly. They do not match `part_definition` (`tps54302`) or `station_definition` (`bench_1`), and a value that matches nothing returns an empty `data`, not an error. See [`MeasurementsQuery.measurement_identities`](../../reference/data/query-api.md#measurementsquery-measurement_identities).

  ```json
  {"step_path": "vout/regulation", "measurement_name": "v_out",
   "characteristic": null, "uut_pin": null,
   "uut_part_number": "PN-100", "station_hostname": "bench-2"}
  ```

  A measurement seen on two parts and two stations comes back as four rows. Pass `step_path`, `measurement_name`, `characteristic` and `uut_pin` from a row to the calls below.
- `testerkit_input_sets` takes `step_path`, `measurement_name`, and optionally `characteristic` and `uut_pin` (matched exactly, null included, as below). It returns one row per input set seen on that measurement: the `input_set_code` a cell carries, and `input_set`, the full set as JSON text. Decode it with `json.loads`. Each entry has `name`, `uut_pin`, `unit`, `value_type` and the value in the field that matches it: `value_int`, `value_double`, `value_bool`, `value_text`, `value_timestamp` or `value_json`. For `vin=5 V` recorded as the integer `5`, `value_type` is `scalar:int` and `value_int` holds `5`; recorded as `5.0`, it is `scalar:float` in `value_double`. See [`MeasurementsQuery.input_sets`](../../reference/data/query-api.md#measurementsquery-input_sets).

Because these two discovery calls cover all time, an identity can return an empty `data` from the cells calls when `since` is recent: nothing was measured in that window.

`testerkit_input_set_cells`, `testerkit_input_set_days` and `testerkit_input_set_values` take the window and filters below. `testerkit_input_set_days` takes the same arguments as `testerkit_input_set_cells` and returns its cells split by station day, oldest day first, each row carrying a `day`. A cell's trend is its rows across the days. See [`MeasurementsQuery.input_set_days`](../../reference/data/query-api.md#measurementsquery-input_set_days). All three require:

- `step_path`: the step's path in the test, such as `vout/regulation` (see [step hierarchy](../../concepts/execution/step-hierarchy.md)).
- `measurement_name`.
- `since`: the first station day to read, `YYYY-MM-DD`. `until` is the last station day, inclusive; leave it out for no upper bound. Both are station days: the calls do not convert them to UTC. To keep one station's days apart from another's, pass `station_hostname` (see [station days and the day label](#station-days-and-the-day-label)).

`testerkit_input_set_values` also requires `input_set_code`, and takes `day` to narrow to one station day of the window.

`characteristic` (the part-spec characteristic the measurement verifies, see [traceability](../execution/traceability.md)) and `uut_pin` (the part pin it was taken at, see [fixtures](../../concepts/configuration/fixtures.md)) match exactly: leave them out and you match only measurements that have none, not any. The same exact match applies to `testerkit_input_sets`. The three calls apply no default phase filter: leave out `test_phase`, or pass `[]`, to include every phase, or pass a list such as `["production", "validation"]`. The window and these filters narrow the cells you get back; they are the same for all three calls, so build them once, but leave `test_phase` out of the arguments you reuse for a drill-down: alongside `cell`, any `test_phase`, even `[]`, is an error.

The five calls return `{"data": [...]}`; the separate [`testerkit_station_day_label`](#station-days-and-the-day-label) returns `{"data": {"label": ...}}`. The cells, days and values calls return a problem object instead for bad arguments (a malformed `since`, an `include` entry with a measurement role): `type`, `title`, `status` (422 for a value that cannot be used) and `detail`, marked as a tool error, so check for an error before you read `data`. A `since` later than `until` is not an error: `data` is empty. An empty `data` list means nothing matched: check `characteristic`, `uut_pin` and the window first.

One cell, as `testerkit_input_set_cells` returns it (a cell with no limits has `null` for all three limit fields; no part, station, phase or outcome is `null` too):

```json
{
  "step_path": "vout/regulation", "measurement_name": "v_out",
  "characteristic": null, "uut_pin": null,
  "input_set_code": "3f9c1a7e5b2d4c80",
  "uut_part_number": "PN-100", "station_hostname": "bench-2", "test_phase": "production",
  "measurement_outcome": "failed", "attempt": "final",
  "limit_low": 4.95, "limit_high": 5.05, "limit_comparator": "GELE",
  "measurement_unit": "V", "row_count": 3, "n": 3,
  "mean": 5.08, "m2": 0.0008, "vmin": 5.06, "vmax": 5.1
}
```

To drill from a cell to its readings, call `testerkit_input_set_values` with the cell as `cell`, passing the cell's `input_set_code` too. Every key field of the cell is matched exactly, null included, and only the cell's own rows come back, including its attempt. Give `cell` instead of `uut_part_number`, `station_hostname`, `test_phase`, `include_retried`, `outcome` and the limit fields; naming any of them with a value alongside `cell` returns a 422 problem object (over MCP, `include_retried=false` and empty limits look the same as leaving them out). For a hand-written query without a cell, those separate filters still work.

```python
# The project root; the testerkit_project init call below returns it. Leave
# `project` out and the tools read the default data directory.
project = "~/my-project"
common = dict(step_path="vout/regulation", measurement_name="v_out",
              since="2026-11-01", project=project)

cells = testerkit_input_set_cells(**common)["data"]
cell = next(c for c in cells if c["measurement_outcome"] == "failed")

rows = testerkit_input_set_values(
    **common,
    input_set_code=cell["input_set_code"],
    cell=cell,
    include=[{"role": "input", "name": "vin"}],  # optional: read-back per row
)["data"]
```

Each row is a measurement row; `include` entries (`{"role": "input" | "output", "name": ...}`) land in the row's `inputs` or `outputs`, and `attempt` says `final` or `retried`. One row, abridged:

```json
{
  "run_id": "6f1e0c52-...", "step_path": "vout/regulation", "vector_index": 1,
  "uut_serial_number": "SN-0042", "measurement_name": "v_out",
  "measurement_value": 5.1, "measurement_unit": "V", "measurement_outcome": "failed",
  "limit_low": 4.95, "limit_high": 5.05, "limit_comparator": "GELE",
  "attempt": "final", "inputs": {"vin": 12.0}, "outputs": {}
}
```

The calls return final attempts only. To see the retried attempts as cells, pass `include_retried=True` to `testerkit_input_set_cells`; each retried cell then drills down with `cell` like any other. The HTTP route `POST /api/metrics/input-set-values` takes the same `cell` field.

#### Station days and the day label

A `day` is a station day, as defined above. With stations in different zones in the result, a day groups each station's own local date, so one day can cover more than 24 hours of real time. To keep stations apart, pass `station_hostname` to the cells, days and values calls.

The cells and days rows carry no label. To caption a table or trend chart, call `testerkit_station_day_label` with the same `part` (a part number or a list of them), `station` (a station hostname or a list of them), `since` and `until` you gave the cells call. It returns `{"data": {"label": ...}}`:

| `label` | When |
|---|---|
| `Day (station time, America/Los_Angeles)` | every run with an offset carries the one zone name |
| `Day (station time, UTC−07:00)` | one offset, and not every such run carries a zone name |
| `Day (station time)` | one station's offsets differ, as across a daylight-saving change |
| `Day (each station's local time)` | several zone names, or several offsets with each station holding one (stations in different zones) |
| `UTC day` | no run in the result recorded an offset |

When only some runs recorded an offset, `; older runs in UTC` ends the parenthesis, as in `Day (station time, America/Los_Angeles; older runs in UTC)`. The runs without an offset were recorded before TesterKit stored one; they sit on their UTC dates, so the suffix says the days mix local and UTC dates. Narrow `since` past those runs to drop it.

`uut_part_number` and `station_hostname` each take one value or a list of values, match exactly and narrow the runs the call reads; an empty list narrows nothing. `since` and `until` (`YYYY-MM-DD`, inclusive) keep only runs whose station day is in the window; runs outside it do not add the suffix. A malformed date returns a 422 problem object, as in the cells calls. A `since` later than `until` matches no runs. Matching no runs also returns `UTC day`, so a `UTC day` label alone does not tell you whether the runs recorded no offset or the filters matched nothing; check the cells call's `data` for rows.

The HTTP route is `GET /api/metrics/station-day-label`, and the Python call is [`MeasurementsQuery.station_day_label`](../../reference/data/query-api.md#measurementsquery-station_day_label). For where the offset comes from and how to set it, see [station time](../../concepts/data/sessions.md#station-time) and [setting the station's time zone](../configuration/configuring-stations.md#setting-the-stations-time-zone).

### `testerkit_project`

The CRUD entry point. One tool with an `action:` argument; the rest of the workflow goes through it.

```python
# Initialize a project (call this first)
result = testerkit_project(action="init", path="~/my-project")
project = result["project_root"]

# List entities of a type
testerkit_project(action="list", type="part", project=project)

# Get one entity
testerkit_project(action="get", type="part", id="tps54302", project=project)

# Save an entity (validated against schema)
testerkit_project(action="save", type="part", id="tps54302",
               content={...}, project=project)

# Read a file or a template
testerkit_project(action="read", path="parts/tps54302.yaml", project=project)
testerkit_project(action="read", path="template:test", project=project)
```

**Entity types depend on the action:**

- `list` / `get` accept: `station`, `part`, `sequence`, `fixture`, `instrument`, `asset`, `run`
- `save` accepts: `station`, `part`, `sequence`, `fixture`, `instrument`, `asset`, `test`

`test` is save-only; `run` is read-only. `project` is not a type — it's the path argument every other call passes.

#### Saving test code with `action="save", type="test"`

When `type="test"`, the tool writes a **Python file** under `<project_root>/tests/`. The `id` is treated as the path, and if it doesn't end in `.py` the tool appends `.py`. Test configuration (limits, sweeps, mocks) goes in a [sequence](../execution/sequences.md) saved with `type="sequence"`; the `id` is the file name under `sequences/`, and the content is validated against the sequence schema on save.

### `testerkit_run`

Runs pytest in mock mode and returns the pass/fail summary. Inputs: `station`, `serial` and `project` are required; `test` (a test file or directory) and `sequence` (a sequence id, `pytest --sequence`) are optional. With neither, the project's `default_sequence` runs; with `test` alone, that file runs as a bare pytest run. **It does not return structured measurement results** — those land in the parquet store and are queried separately via `testerkit_runs` / `testerkit_metrics` / `testerkit_steps`.

`testerkit_run` always runs with `--mock-instruments` — `station=` selects which station's `mock_config` to use, but no real hardware is touched. To run against a real bench, drive pytest directly: `pytest --station=<bench> --uut-serial=<sn>` (see [writing tests](../execution/writing-tests.md)).

```python
result = testerkit_run(
    test="tests/test_tps54302.py",
    station="bench_1",
    serial="SN001",
    project=project,
)

# or run a sequence
result = testerkit_run(sequence="tps54302", station="bench_1", serial="SN001", project=project)
```

Return shape:

```python
{
    "run_id": "abc12345...",                # the newest run in the data directory after pytest exits (or "unknown")
    "status": "passed",                     # one of: "passed" | "failed" | "error"
    "summary": "1 passed in 0.42s",         # pytest's bottom-line summary
    "test": "tests/test_tps54302.py",
    "station": "bench_1",
    "serial": "SN001",
    "started_at": "2026-05-17T...",
    "output": "<last 2000 chars of pytest stdout>",
}
```

`status` is a quick pass/fail/error from the pytest run, not the full outcome — fetch the stored run for the real `outcome` (next block).

For the full `Outcome` value (`passed`/`failed`/`errored`/`skipped`/`done`/`terminated`/`aborted`) that the runtime produces, fetch the run's stored row after it finishes:

```python
run = testerkit_runs(action="get", run_id=result["run_id"], project=project)["run"]
print(run["outcome"])               # one of the Outcome values
```

See [outcomes](../../concepts/execution/outcomes.md) for what each value means.

## What the agent does next

Once the server is registered, the agent drives the datasheet → test workflow through these tools: initialize a project, create a part spec from the datasheet, set up the station, generate tests, run, and inspect results.

Start the conversation by having the agent call:

```python
result = testerkit_project(action="init", path="~/my-hardware-tests")
project = result["project_root"]
```

Then hand the agent the datasheet. See [Datasheet → tests](../catalog/datasheet-to-test.md) for the full walkthrough.

## See also

- [api.md → MCP tools](../../reference/runtime/api.md#tools) — full per-tool reference: parameters, return shapes, every keyword
- [query-api.md](../../reference/data/query-api.md) — the `MeasurementsQuery` methods behind the five measurement-by-test-condition calls
- [Measurements page](../../reference/operator-ui/measurements.md) — the operator-UI page that reads the same cells; [station days](../../reference/operator-ui/measurements.md#station-days) defines its window
- [station time](../../concepts/data/sessions.md#station-time) — the offset each run records and how it sets the station day
- [setting the station's time zone](../configuration/configuring-stations.md#setting-the-stations-time-zone) — the `timezone:` station setting
- [cli.md → testerkit setup](../../reference/cli.md#cli-setup) — `testerkit setup show` and the `--print-only` flag
- [TesterKit fixtures](../../reference/pytest/fixtures.md) — `context`, `verify`, `measure`, and every other fixture this page references
- [outcomes](../../concepts/execution/outcomes.md) — what each `run_outcome` / `step_outcome` / `measurement_outcome` value means
- [capabilities](../../concepts/configuration/capabilities.md) — characteristics, SpecBand, the matching model
- [limits](../execution/limits.md) — the full limit-resolution chain (sequence step / marker / part spec / inline)
- [vector-expansion](../execution/vector-expansion.md) — `sweeps:` shape (cross-product vs zipped), range expanders
- [spec-driven-testing](../execution/spec-driven-testing.md) — `testerkit_characteristics` + part-spec workflow
- [mock-mode](../configuration/mock-mode.md) — `--mock-instruments`, `mock_config:`, the substitution pipeline
- [writing-tests](../execution/writing-tests.md) — pytest-test authoring patterns (for tests written by hand, not by an AI agent)
