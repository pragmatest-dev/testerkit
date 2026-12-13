# Platform Architecture

TesterKit is a **hardware test platform**, not a test framework. Understanding this distinction is key to using TesterKit effectively.

## Platform vs framework

A test framework's job ends at "run the test." A test platform's job is everything around it: store the result, version the config, route signals to instruments, expose what happened to operators and dashboards and AI agents. TesterKit does the platform job and delegates execution to pytest (the primary integration) or any other Python entry point that calls into `TesterKitClient` to submit results.

## What TesterKit provides

The infrastructure pieces a hardware-test team needs whether they're running pytest, a hand-written loop, or a bridge from a non-Python runner:

- **Configuration** — `testerkit.yaml` (project), `stations/*.yaml` (benches), `fixtures/*.yaml` (UUT routing), `parts/*.yaml` (specs), `instruments/**/*.yaml` (instrument capabilities), `assets/*.yaml` (per-unit identity and calibration). All YAML, all Pydantic-validated, all editable without touching test code.
- **Instrument plumbing** — a ready-made handle per instrument from station YAML, the `Mock` substitution for hardware-free tests, switch-route activation through fixture connections. Drivers themselves are user-supplied (PyMeasure, PyVISA, vendor SDK).
- **Capability matching** — does this station have what this part needs? See [capabilities](../configuration/capabilities.md).
- **Results storage** — four stores feeding one queryable surface: the [event log](../data/event-log.md), the run store (parquet), the channel store for time-series, and the file store for artifacts. See [data stores](../data/data-stores.md) for the layout and tradeoffs.
- **Operator surface** — NiceGUI web UI, operator prompts during a test, real-time dashboards.
- **AI surface** — MCP server exposing tools an agent can drive: discovery, matching, run launching, results query. Platform never calls an LLM itself.

## What TesterKit does not provide

- **A test execution engine.** TesterKit delegates to pytest for new projects; non-pytest runners (LabVIEW / TestStand bridges, hand-written loops, etc.) use [`TesterKitClient`](../../reference/runtime/client.md) to submit results.
- **Instrument drivers.** Bring your own — PyMeasure, PyVISA, vendor libraries, or your own classes derived from `Instrument` / `VisaInstrument`. See [custom drivers](../../how-to/configuration/custom-drivers.md).

## Multiple Entry Points

Because TesterKit is a platform, you can access it through multiple entry points:

| Entry Point | Use Case | How It Works |
|-------------|----------|--------------|
| **pytest** | New test development | pytest-native: [`context`](../../how-to/execution/test-context.md), `verify`, `measure` [fixtures](../../reference/pytest/fixtures.md) |
| **CLI** | Operations, debugging | `testerkit runs`, `testerkit show` |
| **HTTP API** | CI/CD, dashboards | `POST /api/runs`, `GET /api/runs/{id}` |
| **MCP Server** | AI integration | Claude Code, other AI agents |
| **Operator UI** | Production floor | NiceGUI web interface |

All entry points share the same:
- Configuration files
- Instrument drivers
- Result storage
- Data models

## pytest integration (primary path)

For new projects, use the pytest plugin. Station YAML declares your instruments; the plugin auto-registers a fixture per role (`dmm`, `psu`, etc.) and supplies `context` / `verify` / `measure` for the test body:

```python
def test_output_voltage(context, psu, dmm, verify):
    psu.set_voltage(context.get_param("vin", 5.0))
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage())
```

`psu` and `dmm` come from `instruments:` in the active station YAML — they aren't built-in fixtures. See [writing-tests](../../how-to/execution/writing-tests.md) for the full pytest-native surface.

## Catch-all (results API)

For any test source that isn't pytest — LabVIEW shelling out, TestStand step calling Python, an ad-hoc characterization script:

```python
from testerkit import TesterKitClient

client = TesterKitClient()

run = client.start_run(
    uut_serial="SN123",
    station_definition="bench_01",
    test_phase="production",
)

with run.step("output_voltage") as step:
    step.measure("output_voltage", 3.31, unit="V", low=3.135, high=3.465)

run.finish()
```

See the [Python client reference](../../reference/runtime/client.md) for the full surface (`start_run`, `RunBuilder.step`, `StepBuilder.measure`, `VectorBuilder` for parametrized steps).

## AI Integration (MCP)

TesterKit exposes its platform services via MCP (Model Context Protocol). Five of the tools read a measurement by its test conditions, using two terms:

- An **input set** is the test conditions a measurement ran at: the input values (such as `vin=5 V, load=1 A`) of the [vector](../../how-to/execution/vector-expansion.md) (one swept combination of inputs) or step that recorded it. A step with no sweep of its own and no configured inputs, outside any outer sweep, records an empty input set.
- A **cell** is an input set split further by part, station, test phase, sequence, outcome, attempt (the final attempt or a retried one) and limit set (the low and high limits and their comparator).

```mermaid
flowchart TB
    agent["AI Agent (Claude Code)"]
    mcp["**MCP Server**<br/><br/>Tools (twenty-four registered, eighteen for agents, all testerkit_*):<br/>• testerkit_project (read and write project YAML)<br/>• testerkit_discover (find instruments)<br/>• testerkit_match (capability check)<br/>• testerkit_run (start a run)<br/>• testerkit_run_status (run progress)<br/>• testerkit_dialogs (a run's operator prompts)<br/>• testerkit_open (browser URLs)<br/>• testerkit_schema (entity JSON schema)<br/>• testerkit_events (query events)<br/>• testerkit_sessions (list sessions)<br/>• testerkit_channels (query logged time-series data)<br/>• testerkit_files (list artifacts)<br/>• testerkit_metrics (yield / Pareto / Ppk)<br/>• testerkit_input_set_cells (summary per cell)<br/>• testerkit_input_set_days (cells by day)<br/>• testerkit_station_day_label (how stations cut their days)<br/>• testerkit_input_sets (input sets of a measurement)<br/>• testerkit_measurement_identities (measurements per part and station)<br/>• testerkit_measurement_find (find measurements by name)<br/>• testerkit_measurement_view (one measurement, summarized)<br/>• testerkit_measurement_rows (its raw readings, paged)<br/>• testerkit_input_set_values (readings behind one cell)<br/>• testerkit_runs (query runs view)<br/>• testerkit_steps (query steps view)"]
    platform["TesterKit Platform Services"]

    agent --> mcp --> platform
```

`testerkit_measurement_identities` lists the measurements, `testerkit_input_sets` lists a measurement's input sets, `testerkit_input_set_cells` summarizes a measurement per cell, `testerkit_input_set_days` gives the same cells day by day (each day is the station's local date, from the UTC offset each run records at its start, or the UTC date for a run that recorded none; see [station days](../../how-to/overview/mcp-integration.md#station-days-and-the-day-label)), `testerkit_station_day_label` says which time zone those days are in for the runs that match your part, station and date filters, and `testerkit_input_set_values` returns the readings behind one cell; `testerkit_measurement_find`, `testerkit_measurement_view` and `testerkit_measurement_rows` find, summarize and read a measurement by its name; see [reading a measurement by test condition](../../how-to/overview/mcp-integration.md#reading-a-measurement-by-test-condition). See the [MCP tool reference](../../reference/runtime/api.md#tools) for all twenty-four tools and their parameters, and [AI integration](ai-integration.md) for how agents use them.

**Important:** TesterKit does NOT call LLMs. It exposes tools for AI agents to call.

## When to use what

| Scenario | Approach |
|---|---|
| New pytest project | pytest-native tests with `context` / `verify` / `measure` fixtures (see [tutorial step 3](../../tutorial/03-fixtures.md)). |
| Existing pytest tests | Drop in TesterKit fixtures, then a [sequence](../../how-to/execution/sequences.md) YAML, incrementally — see [integration/pytest-existing](../../integration/runtime/pytest-existing.md). |
| LabVIEW / TestStand / non-pytest runners | Use [`TesterKitClient`](../../reference/runtime/client.md) to write run results from any Python boundary the other runner can shell out to. |
| AI-assisted test authoring | Run the [MCP server](../../how-to/overview/mcp-integration.md) and point Claude Code / Cursor / Cline at it. |

## How it fits together

```mermaid
flowchart TB
    subgraph UI["USER INTERFACES"]
        direction LR
        cli["CLI"]
        api["API"]
        mcp["MCP"]
        nicegui["UI"]
        pytest["pytest"]
    end

    subgraph Platform["TESTERKIT PLATFORM"]
        direction LR
        cfg["Config"]
        instr["Instruments"]
        match["Matching"]
        results["Results"]
        dialogs["Dialogs"]
        parts["Parts"]
    end

    subgraph Storage["STORAGE LAYER"]
        direction LR
        events["Events<br/>(Arrow)"]
        channels["Channels<br/>(Arrow)"]
        files["Files<br/>(Artifacts)"]
        parquet["Runs<br/>(Parquet)"]
    end

    UI --> Platform --> Storage
```

TesterKit is the infrastructure layer that connects your tests (top) to your data (bottom), whether you run them through pytest, the results API, or a bridge from another runner.


## See also

**Related quadrants:**

- [How-to → Overview](../../how-to/overview/index.md) — how-to entry point for this category
- [Reference → Overview](../../reference/overview/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
