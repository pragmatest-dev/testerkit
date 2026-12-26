# AI-assisted test development via MCP

> **Prerequisites.** `testerkit` installed and on `$PATH` (`pip install testerkit` — distribution `testerkit`, import `testerkit`). One of the supported AI clients listed below — Claude Code, Claude Desktop, OpenAI Codex, GitHub Copilot, Cursor, or Cline. A working project directory (`testerkit init` to scaffold one). For `testerkit_run`, a station configured in `stations/`.

TesterKit exposes a [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) server whose tools expose run/query/authoring actions to AI assistants. The platform does **not** call LLMs itself — it only exposes tools that an AI agent drives.

This page is the operational how-to: registering TesterKit with each supported AI client. For motivation see [concepts/why-ai-integration](../../concepts/overview/ai-integration.md); for the end-to-end workflow walkthrough — now the `testerkit-datasheets` skill's pipeline — see [datasheet-to-test](../instruments/datasheet-to-test.md); for the full inventory of the 12 Agent Skills see [reference/skills](../../reference/overview/skills.md). Per-tool MCP reference: [api.md → MCP tools](../../reference/runtime/api.md#tools).

> **CLI as a peer surface.** Any agent with a terminal — Claude Code with Bash, Cursor with terminal, the GitHub Copilot CLI — can drive TesterKit through `testerkit …` commands instead of (or alongside) MCP. The CLI surface mirrors most of the MCP tools (`testerkit runs`, `testerkit show`, `testerkit discover`, `testerkit metrics`, `testerkit schema`, `testerkit validate`, …). See [reference/cli](../../reference/cli.md). This page is for AI clients that speak MCP natively.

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

All four native-skills clients (Claude Code, Codex, Cursor, Copilot) read `SKILL.md` directly from their skills path — no per-tool adapter or reformatting. See [reference/skills](../../reference/overview/skills.md) for the full skill inventory and why every client reads the same `SKILL.md`.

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

## What the agent does next

Once the server is registered, the agent drives the datasheet → test workflow through [the MCP tools](#the-mcp-tools). initialize a project, create a part spec from the datasheet, set up the station, generate tests, run, and inspect results.

Start the conversation by having the agent call:

```python
result = testerkit_project(action="init", path="~/my-hardware-tests")
project = result["project_root"]
```

Then hand the agent the datasheet. See [Datasheet → tests](../instruments/datasheet-to-test.md) for the full walkthrough.

## The MCP tools

| Tool | Purpose | Detail |
|---|---|---|
| `testerkit_project` | Read, create, save and validate project files: init, list, get, save, read, new, validate | [details below](#testerkit_project) |
| `testerkit_discover` | Scan for connected instruments across all registered protocols (VISA, NI, serial, …) | Returns the list of resources reachable on this host |
| `testerkit_match` | Find compatible instruments and stations | Two modes: requirements (catalog recommendation) and part (compatibility check; returns the same object as `GET /api/match`: every station's coverage, or one station's row plus `compatible` and `matches`) |
| `testerkit_run` | Start a run and return `{run_id, status}` at once | [details below](#testerkit_run) |
| `testerkit_run_status` | Progress and status of any run in the project | [details below](#testerkit_run_status) |
| `testerkit_dialogs` | The operator prompts of every run in the project, whichever process started it: list, get, respond | [details below](#testerkit_dialogs) |
| `testerkit_open` | Get a browser URL for the operator UI | Allowed `type`: `part`, `station`, `run`, `fixture` |
| `testerkit_schema` | Get the JSON Schema for a YAML type | For AI clients that want to validate before saving |
| `testerkit_events` | Query the event store | Filter by session / event type |
| `testerkit_sessions` | List sessions with metadata | Each session = one `connect()` lifetime or pytest run |
| `testerkit_channels` | Query channel data from the streaming store | For waveform / time-series readouts referenced by events |
| `testerkit_files` | List FileStore artifacts (blobs, waveforms, streaming captures) | Each row carries its `file://` URI, name, format, session / run id, created_at |
| `testerkit_metrics` | Compute yield / Pareto / Ppk / retest / time-loss | Aggregations over a date range |
| `testerkit_measurement_identities` | List the measurements seen on each part and station | One row per measurement, part and station; optional `uut_part_number` (a part number) and `station_hostname` (a station hostname) narrow the list; [details below](#reading-a-measurement-by-test-condition) |
| `testerkit_input_sets` | List the input sets of one measurement | Returns each set's `input_set_code` and its full set as JSON text |
| `testerkit_input_set_cells` | Summarize one measurement by test condition over a window of station days | Returns one cell per input set, part, station, phase, sequence, outcome, attempt and limit set, with `row_count`, `n`, `mean`, `vmin` and `vmax` |
| `testerkit_input_set_days` | Return the same cells one station day at a time | Takes the arguments of `testerkit_input_set_cells`; `input_set_codes` is required, one to ten input sets; a cell's trend is its rows across the days |
| `testerkit_station_day_label` | Return the label for the station days of a part or station | Returns `data.label`, for example `Day (station time, America/Los_Angeles)`, or `UTC day` when no run recorded an offset; optional `uut_part_number`, `station_hostname`, `since` and `until` narrow it; [details below](#station-days-and-the-day-label) |
| `testerkit_input_set_values` | Return the raw readings behind one cell | Takes a cell row from `testerkit_input_set_cells` as `cell`; optional `include` adds the vector's input or output values to each row |
| `testerkit_runs` | Query the runs view (filtered, paginated) | Same data the operator-UI runs list reads |
| `testerkit_steps` | Query the steps view (one row per step execution) | Step-level rollup with outcome and timing |
| `testerkit_history` | Why did a reading fail? | Every reading like it with what was recorded, and which variables go with it; [details below](#testerkit_history) |

For each tool's full parameter list and return shape, see [`api.md`](../../reference/runtime/api.md#tools).

Whatever a tool reads, the command line reads too. `testerkit_events` is `testerkit events` (underscores become hyphens), with the tool's parameters as options and `--data-dir` in place of `project`; `testerkit match` takes `--project`. `--json` prints the object the tool returns. `runs`, `metrics`, `discover` and `dialogs` have their own options and output. `testerkit_schema` is `testerkit schema show`, `testerkit_project`'s reads are `part show`, `station list` and the like, `docs show` and `schema enums`, and a run is started with `pytest`. See the [CLI reference](../../reference/cli.md).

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

# Read a shipped docs page (what `testerkit docs show` prints); needs no project
testerkit_project(action="read", path="docs:how-to/execution/sequences")

# Copy a shipped generic instrument definition to instruments/bench_dmm.yaml
testerkit_project(action="new", type="instrument", id="bench_dmm",
               template="generic_dmm", project=project)

# Validate a file or folder; returns what `testerkit validate --json` prints
testerkit_project(action="validate", path="instruments/bench_dmm.yaml", project=project)

# Validate the whole project (leave path out, as `testerkit validate --json` does)
testerkit_project(action="validate", project=project)
```

`new` takes only `type="instrument"`; `id` is the new definition's name (default: the template's id), and a name that is already taken is an error (HTTP 422) that says why. `validate` returns `{"files": [{"file", "status", "errors"}], "passed", "failed"}` with file names relative to the project; leaving `path` out (or passing `.`) checks the same project folders and `testerkit.yaml` as `testerkit validate --json`. `read` of a `docs:` page is also served by `GET /api/read`. `new` is `POST /api/new/instrument` (body `template`, optional `id`, optional `project`) and `validate` is `GET /api/validate` (optional `path=...`; leave it out to check the whole project).

**Entity types depend on the action:**

- `list` / `get` accept: `station`, `part`, `sequence`, `fixture`, `instrument`, `asset`, `profile`, `run`
- `save` accepts: `station`, `part`, `sequence`, `fixture`, `instrument`, `asset`, `profile`, `test`

`test` is save-only; `run` is read-only. A saved `profile`'s `content` has no `id`: the id is its file name under `profiles/`. `list` of `profile` takes optional `test_phase` and `sequence` filters. `project` is not a type — it's the path argument every other call passes.

#### Changing a file that exists

`content` changes only what it states:

- A field left out stays as it is. This applies at every depth, so sending one instrument role leaves the others alone.
- `null` removes a field, and a field with a default goes back to it. On a definition with `base:`, `null` also removes an inherited role or value.
- `on_fail`, `on_error` and `timeout_seconds` of a sequence or profile are the exception: `null` is written, and cancels what would be inherited. A save that leaves one out keeps it, and a save cannot remove such a key from the file; edit the file for that.
- Where the file itself gives `null` a meaning, `null` is written instead: an entry of a map whose values may be empty, such as a profile's or step's `limits` and `prompts`, a `params` entry, or a role's `mock_config`. To remove such an entry, save twice: first the whole map as `null` (`limits: null`), then the entries you want to keep.
- A list that you send is the whole new list. Its items are compared with the file's to keep their comments: an item that is equal, or has the same `name`, is the same item wherever it moved. Where one item is left over on each side between the same two recognised neighbours, it is that item, changed. An item renamed and moved in one save counts as one removed and one added, so its comments go with it. Where several changed between the same neighbours and one of them holds comments, the save is refused: make the changes in separate saves.

The file keeps its comments, key order and layout; only the changed lines are rewritten. A comment above a list item or a field belongs to it and moves or goes with it.

What `get` returns can be sent back as `content`, with changed values. Removing a field from it changes nothing: send `null` to remove it. An `id` in `content` must be the `id` you save to. The `id` is a plain file name: no `/`, `\` or `..`, and no leading `_` or `.`.

`get` returns the file's `version`. Pass it back when you save over that file: if the file changed in between, the save is refused. `preview=True` returns the diff and writes nothing, and needs no version.

```python
station = testerkit_project(action="get", type="station", id="bench_01", project=project)
testerkit_project(action="save", type="station", id="bench_01",
               content={"location": "Lab 2"}, version=station["version"], project=project)
```

A save returns `path`, `diff` (empty when nothing changes) and the new `version`. It is refused, and nothing is written, when:

- the file exists and no `version` is sent (422),
- the `version` is old or the file is gone, or a file appeared where the save would have created one (409): read the file again and repeat the change,
- the file, or the result of the change, does not load (422),
- several list items changed at once and comments cannot be matched to them (422),
- the change cannot be written without rewriting other lines or losing a comment, for example adding to a multi-line `[...]` that does not have one value per line (422): the message names the file, so make that change by hand,
- the file is read-only, or the `id` is not a plain file name (422).

`POST /api/save/{entity_type}/{entity_id}` takes the same `content`, `version` and `preview` and answers the same way. `version` and `preview` do not apply to `type="test"`.

#### Saving test code with `action="save", type="test"`

When `type="test"`, the tool writes a **Python file** under `<project_root>/tests/` (an `id` that starts with `tests/` or `parts/` is taken relative to the project root instead). The `content` must hold the file's source as `code`. The `id` is treated as the path, and if it doesn't end in `.py` the tool appends `.py`. Test configuration (limits, sweeps, mocks) goes in a [sequence](../execution/sequences.md) saved with `type="sequence"`; the `id` is the file name under `sequences/`, and the content is validated against the sequence schema on save.

### `testerkit_run`

Starts a pytest run in the project and returns at once. `project` is required. Every other argument is a launch field, with the name the HTTP `POST /api/runs` body uses: `station_definition`, `uut_serial_number`, `uut_part_number`, `sequence`, `test_profile`, `test_path`, `operator_id`, `mock_instruments` and the rest (see [api.md](../../reference/runtime/api.md#tools)). Left out, a field sends no flag, so a run with no `sequence` follows the project's `default_sequence`, also when `test_path` is given: the path narrows it. `no_sequence=true` runs the path without a sequence. **It does not wait or return results** — poll `testerkit_run_status`, then read the stored run with `testerkit_runs` / `testerkit_metrics` / `testerkit_steps`. It does not need `testerkit serve`; when `testerkit serve` is running on this machine, the result also carries `live_url`, the run's live page. While the run is running, its operator prompts wait for you: see [`testerkit_dialogs`](#testerkit_dialogs).

The run uses the same Python installation as the TesterKit server that starts it, so install your instrument drivers and any other packages your tests import beside `testerkit`, in that environment.

`inputs` is a name-to-value map for the project's `required_inputs:`, the same values the CLI takes as `--<name>` flags. A value given is not asked; a missing one is still asked, as a prompt the agent relays. A name the project does not declare is refused before the run starts.

`testerkit_run` always declares the launch as agent-started (`started_by="agent"` on the HTTP body; there is no argument for it). An agent-started run with real instruments cannot turn auto-confirm on from any source: the `auto_confirm` argument, an inherited `TESTERKIT_AUTO_CONFIRM`, `--auto-confirm` in pytest's `addopts` or `PYTEST_ADDOPTS`, or the profile's `auto_confirm` (the profile the run will use, including one named by `TESTERKIT_TEST_PROFILE`). The launch is refused before it starts, with an error naming the source and how to clear it: unset the variable, choose another profile, launch with `mock_instruments=true`, or ask a person to start the run. `test_path` is one target or a list of them, and `keyword` is a pytest `-k` expression passed as a single argument (never split into options). No `test_path` item can start with `-`; a target that would be read as a pytest option is refused. A launch is also refused, before it starts, when the station it names has a `hostname:` that is not this machine's host name. A person keeps auto-confirm on real hardware as before.

**Limit.** An agent with a shell can run `pytest` or `testerkit` directly and bypass this check. Only the AI host's own permission rules govern what an agent runs in a shell. `started_by` on the HTTP body is declared by the caller and defaults to `operator`, so an agent that posts to `POST /api/runs` without declaring itself is treated as a person. The same holds for `answered_by` on a dialog answer: an agent that relays an answer as `operator` is trusted (Y218).

`mock_instruments` is optional, as on the HTTP `POST /api/runs` body: true passes `--mock-instruments`, false passes `--no-mock-instruments`, and left out sends neither, so the run decides as `pytest` does (the environment variable, then the profile, then `testerkit.yaml`, else off). The approval prompt still appears on every agent call, and the auto-confirm check uses the resolved mock state.

**Inline sequence and profile.** An agent that generated its test definition can run it without saving it. `inline_sequence` takes a whole sequence (the [sequence file](../execution/sequences.md) schema, without an id: the order, steps and `requires:`) and `inline_profile` takes a whole profile (the [profile file](../execution/profiles.md) schema). Both are validated against those schemas before the run starts; a body that does not validate is refused. `inline_sequence` cannot be combined with `sequence` or `no_sequence`, and `inline_profile` cannot be combined with `test_profile` or `no_test_profile`. Nothing is written to the project folder, so the git tree stays clean. While the run is going, the bodies sit in files under the data folder that only the launching user can read (on Linux and macOS); they are deleted when the run ends. If the launcher stops mid-run the files stay, and `testerkit data prune` removes them by age. The run keeps each body as an `inline` section of its [config manifest](../../concepts/data/sessions.md), so it can be regenerated as a file. A run of an inline sequence has `sequence_id` `inline`; an inline profile runs as `profile_id` `inline`. Inline bodies need no station, part, fixture or instrument files. An inline sequence cannot have a call step (a step that runs another sequence): the launch is refused with a 422 naming the step. The auto-confirm rule above reads an inline profile's `auto_confirm` and `mock_instruments` the way it reads a named profile's. An inline body with `marks:` (at the sequence's top level, on a step, or on a profile step) is refused with a 422 naming the key: marks are not accepted in inline bodies for now, so use a sequence or profile file. A `callable:` limit may name a function (`my_limits.vout`); Python text in it is refused with a 422, because a launch can name code that is already on the machine but cannot contain code. An inline body with `mocks:` runs in `development` only; in any other phase the run does not start.

**When the assistant goes.** A run started by `testerkit_run` stops, with its cleanup, when the MCP server that started it ends or loses its connection, for example when an editor window is reloaded. The server does not wait for the cleanup. The run's message says why ([When whatever started the run is gone](../execution/multi-uut-testing.md#when-whatever-started-the-run-is-gone)).

**Approval.** The tool is marked `anthropic/requiresUserInteraction`, so a client that honors it (Claude Code does) asks you to approve every call, including mock runs, even when an allow rule covers the tool. The approval shows the run's content: the test path, the sequence and profile names (which carry their step overrides but are not expanded), any inline sequence and profile in full, and the `mock_instruments` value you gave (left out, the run decides by the cascade above). The tool also carries the hints `destructiveHint=true` and `openWorldHint=false`; `testerkit_run_status` is `readOnlyHint=true`.

```python
result = testerkit_run(
    project=project,
    test_path="tests/test_tps54302.py",
    station_definition="bench_1",
    uut_serial_number="SN001",
    mock_instruments=True,
)

# or run a sequence
result = testerkit_run(
    project=project, sequence="tps54302", station_definition="bench_1", uut_serial_number="SN001"
)
```

Return shape:

```python
{"run_id": "6f1c2d3e-...", "status": "running"}
```

### `testerkit_run_status`

Returns where any run in the project stands, however it was started (the operator UI, this server, the HTTP API, a terminal, an agent's own shell or CI), the same object `GET /api/runs/{run_id}/status` returns. It mirrors the run's row in the runs table:

| Field | Meaning |
|---|---|
| `outcome` | The run's outcome (`passed`, `failed`, `skipped`, `errored`, `terminated`, `aborted` or `done`); empty while the run is going |
| `message` | Why a run that could not finish ended (an operator Stop, a crash outside any step); empty otherwise |
| `started_at`, `ended_at` | When the run started and ended; `ended_at` is empty while it runs |
| `status` | A convenience derived from the rest: `pending` (launched, nothing recorded yet), `running` or `ended` |
| `progress_pct` | The share of the run's planned steps that have ended (100 once it has ended) |
| `current_step` | The step in flight, else the last one that ended |
| `sequence_id` | The sequence the run follows; empty for a plain run. If your launch named no sequence and this has one, something else chose it, such as a profile or the project's `default_sequence` |

A run whose unit failed its limits is `ended` with outcome `failed`; a run that could not finish is `ended` with outcome `errored` (and a `message`). A run whose process died without recording its end does not read `running` forever: it reads `ended` with outcome `aborted`, the outcome the runs database records for it. The runs daemon notices a dead process within about half a minute and records the `aborted` end in the run's event log. A process's exit code never decides a run's outcome: the answer is always what the run recorded. A launch that ended before any run started (a usage error, no tests collected) reads `ended` with no outcome and a `message` such as `launch ended before a run started: pytest exit 4 (usage error)`. A multi-site launch id is no single run's id: it reads its site runs rolled up (`running` while any site's run runs, `ended` once all have, the most severe site outcome, and a `message` such as `3 sites: 2 passed, 1 failed`), read from the stored site runs, so it still answers after a server restart. An id that no run in the project has answers a 404 problem. Pass `project` to read a project other than the one this server was started in.

```python
testerkit_run_status(run_id=result["run_id"])
# {"run_id": "6f1c2d3e-...", "status": "running", "outcome": None, "progress_pct": 30,
#  "current_step": "test_vout", "started_at": "2026-12-07T10:00:00Z", ...}
```

`testerkit_runs(action="get", run_id=...)` returns the run's summary row as `{"run": {...}}` (`run_id` is the run's id, or a start of it that only one run has; `run` is `null` when no run matches). The row carries the run's outcome and times; it does not include the measurements. For those, use the measurement calls under [reading a measurement by test condition](#reading-a-measurement-by-test-condition).

See [outcomes](../../concepts/execution/outcomes.md) for what each value means.

### `testerkit_dialogs`

The operator questions that runs of the project are waiting on, whichever process started them. `action` is `list`, `get` or `respond`; each calls the same function as the HTTP route of the same name (`GET /api/dialogs`, `GET /api/dialogs/{dialog_id}`, `POST /api/dialogs/{dialog_id}/respond`) and returns the same object. `list` takes optional `run_id` and `session_id` filters. The tool never waits: a run holds its question until it is answered, so the agent polls between `testerkit_run_status` checks.

```python
testerkit_dialogs(action="list", run_id=result["run_id"])
# {"dialogs": [{"id": "9c1e...", "type": "confirm", "title": "Confirm", "message": "Connect the probe",
#               "step_name": "test_vout", "agent_answers_allowed": False, ...}]}

testerkit_dialogs(action="respond", dialog_id="9c1e...", confirmed=True)
# {"status": "offered"}
```

A question carries `type` (`confirm`, `choice`, `input`), `message`, `step_name`, `choices` for a choice, `input_type` (`text` or `number`) for an input, and `suggestions` for an input: the recent values for that prompt, newest first, which you can offer the user. Answer a confirm with `confirmed=True`, a choice with `choice` (the index into `choices`), an input with `value`; `cancelled=True` cancels and ends the run. These are arguments of the call itself. An answer that does not fit the question comes back as a 422 problem saying why. Pass `project` when the server's working directory is not the project, or it sees no questions.

`respond` offers the answer; it does not say the run took it. The asking run takes the first valid offer, so list again to see whether the question closed.

The agent asks you and responds with your answer, leaving `answered_by` at its default `operator`; that answer is recorded as yours. `answered_by="agent"` is for an answer the agent chose itself. A run accepts it only with mock instruments (the development phase alone is not enough); on real instruments the run ignores it and the question stays open.

### Reading a measurement by test condition

Five calls answer "how does this measurement behave at each test condition, and which readings are behind that number?" In order of use: `testerkit_measurement_identities` finds the measurement, `testerkit_input_sets` decodes an input set, `testerkit_input_set_cells` and `testerkit_input_set_days` summarize the measurement, and `testerkit_input_set_values` returns the readings behind one cell.

- **Input set**: the input values a measurement was recorded at, such as `vin=5 V, load=1 A`, taken from the vector it ran in (see [vector expansion](../execution/vector-expansion.md)). Each set has a short `input_set_code`.
- **Limit set**: the measurement's `limit_low`, `limit_high` and `limit_comparator` (see [limits](../execution/limits.md)).
- **Station day**: the calendar date of a run's start at the station that ran it, from the UTC offset the run recorded when it started. A run that crosses local midnight stays on its start day. A run recorded without an offset (before TesterKit stored one) counts on its UTC date. See [station time](../../concepts/data/sessions.md#station-time) and [station days](../../reference/operator-ui/measurements.md#station-days); the zone comes from the machine's clock unless the station sets [`timezone:`](../configuration/configuring-stations.md#setting-the-stations-time-zone).
- **Cell**: an input set split further by part (`uut_part_number`), station (`station_hostname`), test phase (`test_phase`), sequence (`sequence_id`), outcome (`measurement_outcome`), attempt (`final`, or `retried` for a superseded attempt) and limit set. One input set with two parts, or two limit sets, is two or more cells. Its statistics are `row_count` (every row in the cell), `n` (the rows that hold a value), `mean`, `m2` (the sum of squared deviations from the mean) and `vmin` / `vmax`. See [`MeasurementsQuery.input_set_cells`](../../reference/data/query-api.md#measurementsqueryinput_set_cells).

Two read-only calls tell you what to ask the others, and neither takes a time window:

- `testerkit_measurement_identities` takes optional `uut_part_number` and `station_hostname` and returns one row per measurement, part and station it was seen on. They match the run columns of the same names, exactly. They do not match `part_definition` (`tps54302`) or `station_definition` (`bench_1`), and a value that matches nothing returns an empty `data`, not an error. See [`MeasurementsQuery.measurement_identities`](../../reference/data/query-api.md#measurementsquerymeasurement_identities).

  ```json
  {"step_path": "vout/regulation", "measurement_name": "v_out",
   "characteristic": null, "uut_pin": null,
   "uut_part_number": "PN-100", "station_hostname": "bench-2"}
  ```

  A measurement seen on two parts and two stations comes back as four rows. Pass `step_path`, `measurement_name`, `characteristic` and `uut_pin` from a row to the calls below.
- `testerkit_input_sets` takes `step_path`, `measurement_name`, and optionally `characteristic` and `uut_pin` (matched exactly, null included, as below). It returns one row per input set seen on that measurement: the `input_set_code` a cell carries, and `input_set`, the full set as JSON text. Decode it with `json.loads`. Each entry has `name`, `uut_pin`, `unit`, `value_type` and the value in the field that matches it: `value_int`, `value_double`, `value_bool`, `value_text`, `value_timestamp` or `value_json`. For `vin=5 V` recorded as the integer `5`, `value_type` is `scalar:int` and `value_int` holds `5`; recorded as `5.0`, it is `scalar:float` in `value_double`. See [`MeasurementsQuery.input_sets`](../../reference/data/query-api.md#measurementsqueryinput_sets).

Because these two discovery calls cover all time, an identity can return an empty `data` from the cells calls when `since` is recent: nothing was measured in that window.

`testerkit_input_set_cells`, `testerkit_input_set_days` and `testerkit_input_set_values` take the window and filters below. `testerkit_input_set_days` takes the same arguments as `testerkit_input_set_cells` and returns its cells split by station day, oldest day first, each row carrying a `day`. It requires `input_set_codes`, one to ten input sets. A cell's trend is its rows across the days. See [`MeasurementsQuery.input_set_days`](../../reference/data/query-api.md#measurementsqueryinput_set_days). All three require:

- `step_path`: the step's path in the test, such as `vout/regulation` (see [step hierarchy](../../concepts/execution/step-hierarchy.md)).
- `measurement_name`.
- `since`: the first station day to read, `YYYY-MM-DD`. `until` is the last station day, inclusive; leave it out for no upper bound. Both are station days: the calls do not convert them to UTC. To keep one station's days apart from another's, pass `station_hostname` (see [station days and the day label](#station-days-and-the-day-label)).

`testerkit_input_set_values` also requires `input_set_code`, and takes `day` to narrow to one station day of the window.

`characteristic` (the part-spec characteristic the measurement verifies, see [traceability](../execution/traceability.md)) and `uut_pin` (the part pin it was taken at, see [fixtures](../../concepts/configuration/fixtures.md)) match exactly: leave them out and you match only measurements that have none, not any. The same exact match applies to `testerkit_input_sets`. The three calls apply no default phase filter: leave out `test_phase`, or pass `[]`, to include every phase, or pass a list such as `["production", "validation"]`. The window and these filters narrow the cells you get back; they are the same for all three calls, so build them once, but leave `test_phase` out of the arguments you reuse for a drill-down: alongside `cell`, any `test_phase`, even `[]`, is an error. `input_set_codes` (a list of `input_set_code` values from `testerkit_input_sets` or a cell) keeps only those input sets in the cells and the day rows; leave it out for every input set (`testerkit_input_set_values` takes one `input_set_code` instead). `sequence_id` narrows the cells to one sequence (the run's `sequence_id`, exact match); leave it out for every sequence. A run that recorded no sequence has `null` for `sequence_id` and cannot be selected with the filter; read it from the unfiltered cells. Like `test_phase`, leave `sequence_id` out of the arguments you reuse for a drill-down.

The five calls return `{"data": [...]}`; the separate [`testerkit_station_day_label`](#station-days-and-the-day-label) returns `{"data": {"label": ...}}`. The cells, days and values calls return a problem object instead for bad arguments (a malformed `since`, an `include` entry with a measurement role): `type`, `title`, `status` (422 for a value that cannot be used) and `detail`, marked as a tool error, so check for an error before you read `data`. Both calls also refuse an answer that is too large instead of cutting it. `testerkit_input_set_cells` refuses a window of more than 5,000 cells, and `testerkit_input_set_days` more than 5,000 day rows or an `input_set_codes` list of zero or more than ten entries. The refusal is the same problem object, marked as a tool error, and its `detail` says what to narrow: pass `input_set_codes` (from `testerkit_input_sets`), a part, a station, a phase, or a shorter window. The limits are the settings in [chart limits on the HTTP routes](../../reference/data/query-api.md#chart-limits-on-the-http-routes). A `since` later than `until` is not an error: `data` is empty. An empty `data` list means nothing matched: check `characteristic`, `uut_pin` and the window first.

One cell, as `testerkit_input_set_cells` returns it (a cell with no limits has `null` for all three limit fields; no part, station, phase, sequence or outcome is `null` too):

```json
{
  "step_path": "vout/regulation", "measurement_name": "v_out",
  "characteristic": null, "uut_pin": null,
  "input_set_code": "3f9c1a7e5b2d4c80",
  "uut_part_number": "PN-100", "station_hostname": "bench-2", "test_phase": "production",
  "sequence_id": "regulation-sweep", "measurement_outcome": "failed", "attempt": "final",
  "limit_low": 4.95, "limit_high": 5.05, "limit_comparator": "GELE",
  "measurement_unit": "V", "row_count": 3, "n": 3,
  "mean": 5.08, "m2": 0.0008, "vmin": 5.06, "vmax": 5.1
}
```

To drill from a cell to its readings, call `testerkit_input_set_values` with the cell as `cell`, passing the cell's `input_set_code` too. Every key field of the cell is matched exactly, null included, and only the cell's own rows come back, including its attempt. Give `cell` instead of `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id`, `include_retried`, `outcome` and the limit fields; naming any of them with a value alongside `cell` returns an error (HTTP 422) that says why (over MCP, `include_retried=false` and empty limits look the same as leaving them out). For a hand-written query without a cell, those separate filters still work.

```python
# The project root; the testerkit_project init call above returns it. Leave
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

The cells and days rows carry no label. To caption a table or trend chart, call `testerkit_station_day_label` with the same `uut_part_number` (a part number or a list of them), `station_hostname` (a station hostname or a list of them), `since` and `until` you gave the cells call. It returns `{"data": {"label": ...}}`:

| `label` | When |
|---|---|
| `Day (station time, America/Los_Angeles)` | every run with an offset carries the one zone name |
| `Day (station time, UTC−07:00)` | one offset, and not every such run carries a zone name |
| `Day (station time)` | one station's offsets differ, as across a daylight-saving change |
| `Day (each station's local time)` | several zone names, or several offsets with each station holding one (stations in different zones) |
| `UTC day` | no run in the result recorded an offset |

When only some runs recorded an offset, `; older runs in UTC` ends the parenthesis, as in `Day (station time, America/Los_Angeles; older runs in UTC)`. The runs without an offset were recorded before TesterKit stored one; they sit on their UTC dates, so the suffix says the days mix local and UTC dates. Narrow `since` past those runs to drop it.

`uut_part_number` and `station_hostname` each take one value or a list of values, match exactly and narrow the runs the call reads; an empty list narrows nothing. `since` and `until` (`YYYY-MM-DD`, inclusive) keep only runs whose station day is in the window; runs outside it do not add the suffix. A malformed date returns an error (HTTP 422) that says why, as in the cells calls. A `since` later than `until` matches no runs. Matching no runs also returns `UTC day`, so a `UTC day` label alone does not tell you whether the runs recorded no offset or the filters matched nothing; check the cells call's `data` for rows.

The HTTP route is `GET /api/metrics/station-day-label`, and the Python call is [`MeasurementsQuery.station_day_label`](../../reference/data/query-api.md#measurementsquerystation_day_label). For where the offset comes from and how to set it, see [station time](../../concepts/data/sessions.md#station-time) and [setting the station's time zone](../configuration/configuring-stations.md#setting-the-stations-time-zone).

### `testerkit_history`

Gives the evidence for why a reading failed, from the stored history. It names no cause: the agent, or you, finds the variable that matters in the evidence, and a test confirms it. It reads only; it runs nothing and calls no model.

```python
testerkit_history(run_id="a4f8b201", project=project)
testerkit_history(run_id="a4f8b201", measurement_name="dropout_voltage", project=project)
```

With `run_id` alone it looks at every failed reading of the run (the final attempt of a retried test). With `measurement_name` it looks at that measurement at every condition of the run, passed or failed. `GET /api/runs/{run_id}/history?measurement_name=...` returns the same object. An unknown run is an error (404). A run that has not finished, a run with no failed reading and a name the run did not record are not errors: `message` says which.

For each reading in `readings`:

| Field | What it holds |
|---|---|
| `summary` | How many other units were measured at these conditions, what they read and how many failed |
| `table` | CSV, oldest first: one line per reading, with every recorded variable that changed. Times are station time |
| `patterns` | Every variable with the average reading for each of its values, the strongest first, and `chance` |
| `always_together` | Variables that changed exactly when a column of the table did. They are left out of the table, because the data cannot tell them apart from it |
| `never_changed` | Variables with the same value in every run. The ones every reading shares are given once, at the top level |
| `never_recorded` | Lot, revision, fixture serial number, operator and git commit, when no run has them. Worth asking about |
| `same_run` | This measurement at the run's other conditions, with limit and nominal |
| `readings_left_out` | The table holds at most the 150 readings nearest in time; how many more there are |

Beside `readings`, the result has an `overview`: CSV with one line per run of the part in this test phase and one column per check the run made, a check being a measurement at one set of conditions. It shows whether a unit is off in one check or in many. A value that failed ends in `F`, and after a retry the last value counts. It holds at most 2,400 values from the 150 runs nearest in time. When a run made more checks than fit, it keeps the failed ones and those where the run differs most from the other units, and `overview_checks_left_out` counts the rest.

`text` at the top level says the summary, the three strongest patterns and what changed together as short lines, without the table.

**Which readings are compared.** Finished runs with the same part number and test phase, and the same step, measurement name, characteristic, pin and conditions (input values). The same name recorded by another step is another measurement, so a sweep run under its own step name is not in this history.

**Which variables.** The run's station, fixture, operator, lot, revisions, code version and limits; each instrument's serial number, firmware and calibration due date, as `<role>.serial_number` and so on; which instruments were mocked; values recorded for the [whole run](../execution/test-context.md#record-run-level-values), such as room temperature; and values observed with the reading. Waveforms and files are left out.

**`chance`.** The readings are shuffled 200 times. `chance` is how often at least one variable in the table goes with the shuffled readings as strongly as this one goes with the real ones. Near 0 is unlikely to be chance; near 1 is what chance gives. Numbers with more than three values are compared as thirds, low to high. It looks at one variable at a time, so drift, a combination of two variables or a fault that comes and goes may show only in the table. A low `chance` says a variable goes with the readings, not that it causes them.

Repairs and reseating are not recorded unless your test records them. Mocks run only in `development`, so mock runs are not compared with `production` readings, but they are compared with other `development` readings; the table shows which instruments were mocked.

## See also

- [api.md → MCP tools](../../reference/runtime/api.md#tools) — full per-tool reference: parameters, return shapes, every keyword
- [query-api.md](../../reference/data/query-api.md) — the `MeasurementsQuery` methods behind the five measurement-by-test-condition calls
- [Measurements page](../../reference/operator-ui/measurements.md) — the operator-UI page that reads the same cells; [station days](../../reference/operator-ui/measurements.md#station-days) defines its window
- [station time](../../concepts/data/sessions.md#station-time) — the offset each run records and how it sets the station day
- [setting the station's time zone](../configuration/configuring-stations.md#setting-the-stations-time-zone) — the `timezone:` station setting
- [cli.md → testerkit setup](../../reference/cli.md#testerkit-setup-group) — `testerkit setup show` and the `--print-only` flag
- [TesterKit fixtures](../../reference/pytest/fixtures.md) — `context`, `verify`, `measure`, and every other fixture this page references
- [outcomes](../../concepts/execution/outcomes.md) — what each `run_outcome` / `step_outcome` / `measurement_outcome` value means
- [capabilities](../../concepts/configuration/capabilities.md) — characteristics, SpecBand, the matching model
- [limits](../execution/limits.md) — the full limit-resolution chain (sequence step / marker / part spec / inline)
- [vector-expansion](../execution/vector-expansion.md) — `sweeps:` shape (cross-product vs zipped), range expanders
- [spec-driven-testing](../execution/spec-driven-testing.md) — the part-spec `characteristics:` workflow
- [mock-mode](../configuration/mock-mode.md) — `--mock-instruments`, `mock_config:`, the substitution pipeline
- [writing-tests](../execution/writing-tests.md) — pytest-test authoring patterns (for tests written by hand, not by an AI agent)
