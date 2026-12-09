![TesterKit](_assets/branding/testerkit-wordmark.png)

# TesterKit Documentation

TesterKit is a Python-native hardware test platform for the AI-assisted era.

## Documentation Sections

| Section | Description |
|---------|-------------|
| [Tutorial](tutorial/) | Engineer's First Project - progressive learning path |
| [How-To Guides](how-to/execution/writing-tests.md) | Step-by-step guides for common tasks |
| [Concepts](concepts/) | Parts, stations, capabilities, fixtures, and matching |
| [Reference](reference/runtime/api.md) | MCP tools, HTTP endpoints, CLI, models |
| [Integration](integration/) | Adopt TesterKit with existing tests and infrastructure |
| [Examples](https://github.com/pragmatest-dev/testerkit/tree/main/examples) | Twelve runnable example projects: a seven-rung adoption ladder (01-vanilla → 07-profiles), plus five standalone topical examples (08-waveform-evidence → 12-parallel-sites) |

## Quick Start

**Run your first test:**
```bash
pip install testerkit
testerkit init my_project --tier bringup && cd my_project
pytest -v
```

One test passes against a mock instrument with no station or hardware. [Quick Start](tutorial/quickstart.md) shows the output and the files; [Tiers](concepts/overview/tiers.md) lists what the other `--tier` values add.

**Start the UI:**
```bash
testerkit serve
```

**Configure for [Claude Code](how-to/overview/mcp-integration.md):** (Anthropic's terminal AI coding assistant)
```bash
testerkit setup claude-code
```

## Architecture Overview

```mermaid
flowchart TB
    subgraph User["User Layer"]
        direction LR
        pytest["pytest tests"]
        cli["CLI"]
        ui["UI (NiceGUI)"]
        mcp["MCP Server"]
    end

    subgraph Platform["Platform Layer"]
        direction LR
        cfg["Config Loader"]
        drv["Instrument Drivers"]
        match["Matching Service"]
        part["Part Specs"]
        station["Station Configs"]
        data["Data Backend"]
    end

    subgraph Storage["Storage Layer"]
        direction LR
        events["Events<br/>(Arrow IPC + DuckDB)"]
        channels["Channels<br/>(time-series)"]
        files["Files<br/>(artifacts)"]
        parquet["Runs<br/>(Parquet)"]
    end

    pytest --> Platform
    cli --> Platform
    ui --> Platform
    mcp --> Platform
    Platform --> Storage
```

## Key Features

- **pytest integration** — Use familiar pytest patterns with hardware
- **Config-driven** — YAML configuration, Pydantic validation
- **Capability matching** — Automatically match parts to compatible stations
- **Simulated mode** — Develop without hardware
- **AI-ready** — MCP server for Claude Code, Cursor, Cline
- **Event log** — Typed event stream with Arrow IPC storage and DuckDB queries
- **Channel store** — Time-series instrument data with M4 display reduction
- **Parquet storage** — Efficient columnar storage for analytics
- **Live monitoring** — Real-time event subscriptions via Arrow Flight

## Learning Paths

### New to TesterKit?

Start with the [Tutorial](tutorial/) — a progressive learning path from your first test to production deployment.

### Have Existing Tests?

Check out [Integration](integration/) — guides for adopting TesterKit incrementally with LabVIEW, TestStand, or existing pytest suites.

### Quick Reference

Jump to [Reference](reference/runtime/api.md) for API documentation, configuration schemas, and CLI commands.

## Project Structure

```text
testerkit/
├── models/          # Pydantic models for every YAML entity (project, station, part, capability, ...)
├── store.py         # Canonical YAML I/O — every read/write of instrument / station / part / fixture YAML
├── instruments/     # Instrument base classes (Instrument, VisaInstrument) + Mock factory
├── matching/        # Capability matching service
├── pytest_plugin/   # pytest plugin (fixtures, markers, sweeps, hooks)
├── execution/       # Test-execution helpers (verify, limits, cascade, sequence layering, run and session scope, sites)
├── data/            # Parquet schema + backend, event log/store, run store, channel store
├── mcp/             # MCP server (21 `testerkit_*` tools)
├── api/             # HTTP API (FastAPI)
├── ui/              # Operator UI (NiceGUI)
└── client.py        # Python client library
```

## Getting Help

- **GitHub Issues:** [Report bugs and request features](https://github.com/pragmatest-dev/testerkit/issues)
- **CLI Help:** `testerkit --help`
