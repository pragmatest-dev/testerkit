# MCP server

The MCP server is the program that gives an AI assistant TesterKit's tools, for example `testerkit_runs`, which lists the saved [runs](../runs/runs.md). MCP, the [Model Context Protocol](https://modelcontextprotocol.io/docs/getting-started/intro), is a standard that many assistants support, so the same server works with each of them.

An assistant that can use a terminal can also work with the [commands](../reference/cli.md). One without a terminal needs the server.

## Server

The assistant starts the server itself, with the command that [`testerkit setup`](connect-an-agent.md) registered:

```bash
testerkit mcp serve
```

The two talk over the program's standard input and output. The server needs no `testerkit serve`, the program behind the [operator screens](../operator-ui/tour.md), and it ends with the assistant.

Most tools take `project`, the path of the project folder. The tools that read results use the folder the server was started in when it is left out. **Start the assistant in the project folder.** `testerkit_match` looks for instrument definitions only there, even when `project` names another folder, and then reports instruments as missing.

## Tool groups

**Project files**

- `testerkit_project` creates a project, and lists, reads, checks and saves its files. It also reads the [shipped docs](docs-for-agents.md).
- `testerkit_schema` gives the allowed settings of a kind of file, such as a station.

**Discovery and matching**

- `testerkit_discover` scans for connected instruments.
- `testerkit_match` compares what a part needs with what each station can do. See [Matching](../stations/matching.md).

**Runs and prompts**

- `testerkit_run` starts a run. See [Agent runs](agent-runs.md).
- `testerkit_run_status` says how far a run is and how it ended.
- `testerkit_prompts` lists and answers the questions a run asks.

**Data and metrics**

- `testerkit_runs` and `testerkit_steps` read the results.
- `testerkit_history` gathers the readings that belong to a failure.
- `testerkit_metrics` computes yield, the most frequent failures and other [metrics](../analysis/metrics.md).
- `testerkit_events`, `testerkit_sessions`, `testerkit_channels` and `testerkit_files` read the other [data stores](../data/data-stores.md).
- `testerkit_measurement_identities` lists the exact names of measurements and their steps.
- `testerkit_input_sets` lists the sets of conditions a measurement was taken under, each with a code.
- `testerkit_input_set_cells` summarizes a measurement for each set, `testerkit_input_set_days` does so day by day, and `testerkit_input_set_values` returns the single readings.
- `testerkit_station_day_label` says which time zone those days are in.
- `testerkit_open` gives the address of a run, part, station or fixture in the operator screens.

[MCP tools](../reference/mcp-tools.md) lists the arguments of each.

The server also offers a prompt, a ready-made instruction that you can pick in the assistant: `datasheet-to-test`. See [Datasheet to tests](datasheet-to-tests.md).

## File changes

A definition, such as a station, is checked before it is saved. One with an unknown setting is refused:

```text
Content does not match the part schema: part_no: Extra inputs are not permitted
```

To change a definition that exists, the assistant has to send the version it read. If the file has changed since, or no version is sent, nothing is written. It can also ask for a preview of the change.

A sequence whose step names a test that doesn't exist is saved, and the answer names it under `warnings`. So does the answer of a save over HTTP.

**A Python test file has no such check.** Saving one replaces the file with that name. Keep the project in Git, so that you can see and undo it.

## Validation

`testerkit_project` with `action="validate"` returns what `testerkit validate --json` prints: each file with its status, errors, [warnings and notes](../configuration/validation.md#validate-command), and how many passed and failed. Without `path`, or with `.`, it checks the [whole project](../configuration/validation.md#validate-command). With `path`, it checks that file or folder:

```text
testerkit_project(action="validate", project="/path/to/project")
testerkit_project(action="validate", path="stations", project="/path/to/project")
```

The HTTP API has the same check as `GET /api/validate`, where `path` is optional too.

## HTTP API

In the [HTTP API](../reference/http-api.md) of `testerkit serve`, lists, filters and errors have the same names. This tool call and this request return the same object:

```text
testerkit_runs(action="list", uut_serial_number="SN105")
GET /api/runs?uut_serial_number=SN105
```

Shortened to a few fields:

```json
{"runs": [
  {"run_id": "d956083c-bd5f-4772-8f8d-97a271f82070", "uut_serial_number": "SN105", "outcome": "failed"},
  {"run_id": "2c3598d0-b43d-44e1-8855-d2a70c724231", "uut_serial_number": "SN105", "outcome": "failed"}
]}
```

A misspelled filter is an error in both, so a typing mistake can't return the wrong runs. The tool says:

```text
Unknown argument outcom for testerkit_runs
```

The two differ here:

- **One run:** `GET /api/runs/{run_id}` and `testerkit_runs` with `action="get"` return the same: the run with its steps, readings and TesterKit's [warnings](../data/events.md#warnings) during it. `testerkit_steps` returns the steps alone.
- **Creating a project** is possible only with the tool.
- **Trying [refused runs](../data/refused-runs.md#recover-refused-runs) again** is possible only with the HTTP API.

Each tool that reads results also has a command of the same name. `testerkit history` prints the data of `testerkit_history`, and with `--json` in the form the tool returns.

## Approval

The server marks `testerkit_run` as a tool that needs your approval for each call, because a run can switch on real outputs. The assistant decides whether to ask. Check that yours does before you connect a real bench.

The approval shows the arguments of the call. Look at `mock_instruments` first: `true` replaces the instruments with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values, and `false` controls the real ones. If it is missing, the project's settings decide.

The server marks the tools that only read, such as `testerkit_runs` and `testerkit_metrics`, so an assistant can tell them from tools that change something. Whether it still asks you depends on the assistant and its settings. Three tools besides `testerkit_run` don't have that mark: `testerkit_project` can change files, `testerkit_prompts` can answer a prompt of a run, and `testerkit_discover` contacts instruments.

## Related pages

- [Connect an agent](connect-an-agent.md): register the server.
- [MCP tools](../reference/mcp-tools.md): every tool and argument.
- [HTTP API](../reference/http-api.md): the same data for your own programs.
- [Agent runs](agent-runs.md): what `testerkit_run` does.
