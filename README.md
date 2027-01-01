# TesterKit

[![PyPI](https://img.shields.io/pypi/v/testerkit.svg)](https://pypi.org/project/testerkit/)
[![Python](https://img.shields.io/pypi/pyversions/testerkit.svg)](https://pypi.org/project/testerkit/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](./LICENSE)
[![CI](https://github.com/pragmatest-dev/testerkit/actions/workflows/ci.yml/badge.svg)](https://github.com/pragmatest-dev/testerkit/actions/workflows/ci.yml)

**Python hardware test platform for electronics validation and production.**

TesterKit is a hardware test platform for test engineers. The main path is plain pytest — you write ordinary pytest functions and TesterKit handles the parts that aren't your test: instrument setup, limit checking, results storage, operator UI. Already running LabVIEW, TestStand, or custom scripts? A results API records runs from any source, so you can adopt TesterKit without rewriting your suite. Tests run against mock instruments out of the box — start without hardware, move to a real bench later.

> **This branch is the next version, 0.8.0, which isn't released yet.** `pip install testerkit` gives you 0.7.4, where some settings and commands have other names. Its pages are under the tag [v0.7.4](https://github.com/pragmatest-dev/testerkit/tree/v0.7.4/docs).

## Get started in under a minute

```bash
pip install testerkit
testerkit init my_project --tier bringup && cd my_project
pytest -v
```

```
tests/test_example.py::test_rail_within_spec PASSED                      [100%]

============================== 1 passed in 0.06s ===============================
```

The test passes against a mock instrument, with no station, part or hardware. The [tutorial](./docs/get-started/tutorial/index.md) builds a project like this one step by step.

**Or explore it without installing:** [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/pragmatest-dev/testerkit-starter) — a browser sandbox with mock instruments, the UI, analytics, and AI. Real instrument control needs a local install.

## What `--tier bringup` generated

```python
# tests/test_example.py
@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "nominal": 3.3, "unit": "V"})
def test_rail_within_spec(dmm, verify) -> None:
    verify("v_rail", float(dmm.measure_dc_voltage()))
```

`dmm` is a mock fixture from `tests/conftest.py`. `verify` comes from the TesterKit plugin for pytest: it records the measurement and checks it against the `v_rail` limit. `testerkit.yaml` sets `data_dir: data` and `mock_instruments: true`, so each run is a parquet file under `my_project/data/runs/runs/<date>/`. For a project with a station, part and fixture, make one in a new folder with `--tier bench`; see [the project tiers](./docs/get-started/quickstart.md#new-project).

## Learning path

After the first test runs, the recommended progression:

1. **[Tutorial](./docs/get-started/tutorial/index.md)** — Nine lessons from a plain pytest test to a production run on real instruments. Read in order; each adds one thing to the last.
2. **[Examples](./examples/README.md)** — A seven-step learning chain (`01-vanilla` → `07-profiles`), each a diff off the last, plus five standalone topical examples (`08-waveform-evidence` → `12-parallel-sites`) covering evidence, streaming, artifacts, querying, and multi-site. Clone, run, modify.
3. **[Glossary](./docs/reference/glossary.md)** — What each word means: station, fixture, part, sequence, capability, vector.

When you're ready to leave mocks behind, [Set up a station](./docs/stations/set-up-a-station.md) covers the transition.

```bash
testerkit discover                 # scan for real instruments
testerkit station setup            # scan and assign roles interactively
testerkit test new output_voltage  # scaffold a new test
pytest --mock-instruments       # develop without hardware
pytest --station-definition=my_bench       # run against real instruments
testerkit runs                     # see results
```

## Design principles

1. **Built for hardware test, end to end** — Every measurement carries its limits, signal path, and the instrument that took it (with serial, cal date, firmware) — a field failure traces back to the exact bench state. Yield, Cpk, Pareto, retest, and time-loss analytics ship built in. Industry exporters (STDF, HDF5, TDMS, MDF4) bridge your reporting pipeline.
2. **Everything is a file you can version** — Limits, stations, parts, fixtures, sequences, results — all files. Edit them in your text editor, diff them in git, review changes like code. A project moves between machines as a folder.
3. **Open and extensible, no lock-in** — Pytest tests (plus its plugin ecosystem), PyVISA for any VISA-compatible instrument, YAML config, Parquet results that any data tool can read. All open source. If you change your mind about TesterKit, your tests, configs, and results travel with you.
4. **AI-ready, never AI-dependent** — Built on technology AI assistants know deeply (pytest, YAML, Python, markdown). MCP tools expose every TesterKit operation; JSON Schemas act as guardrails for any config the AI writes. The platform itself never calls out to an AI model.
5. **Starts simple, grows with you** — After install, `pytest` passes on any machine — no server, no account, no hardware needed to begin. Add what you need as you need it: measurement logging, station config, part specs, capability matching — in whatever order fits your project.

## Project layout

```
parts/*.yaml           → Part characteristics and tolerances
instruments/*.yaml        → Instrument definitions: capabilities and accuracy
stations/*.yaml           → Which instruments are at this bench
fixtures/*.yaml           → How UUT pins connect to instruments
sequences/*.yaml          → What to test and in what order
tests/*.py                → Test code
data/*.parquet            → Measurements (run output, gitignored)
```

Your specs, stations, limits, and tests are all files — versioned in git. You get diffs on limit changes, code review on test sequences, and a history of every config change. (Run results land in `data/`, which stays out of git.)

## `verify()` vs plain `assert`

Plain `assert` for pass/fail checks:

```python
def test_power_on(psu):
    psu.enable_output()
    assert psu.get_status() == "ON"
```

`verify()` when you need recorded measurements:

```python
def test_rail_3v3(context, psu, dmm, verify):
    psu.set_voltage(context.get_param("vin"))
    psu.enable_output()
    verify("rail_3v3", float(dmm.measure_dc_voltage()))
    # → limit-checked against the YAML next to the test or your part spec
    # → logged to your results file with the instrument that took it
```

Sweeps, limits, mocks, and retries are all controlled from a YAML
file alongside the test — no extra wrapper code in your test function.

## Capability matching

"We're bringing up a new board — do we have the instruments to test it?"

```python
testerkit_match(requirements=[
    {"function": "dc_voltage", "direction": "input", "range_max": 50, "unit": "V"},
    {"function": "dc_current", "direction": "output", "range_max": 3, "unit": "A"},
])
# → Keysight 34461A covers dc_voltage input
# → Keysight E36312A covers dc_current output
```

TesterKit exposes this as an MCP tool, so an AI assistant can answer it directly from your catalog.

## AI integration

Connect Claude Code or any AI assistant to your test system. Optional, not required.

```bash
testerkit setup claude-code    # Add to Claude Code
testerkit mcp serve            # Any MCP-compatible AI tool
```

An AI assistant can read a datasheet, extract specs, recommend instruments, generate configs, and scaffold tests for you to review.

## CLI

```bash
testerkit init <name> [--tier bringup|bench|factory]  # New project
testerkit discover [--visa]        # Scan for instruments
testerkit station setup            # Interactive station setup
testerkit test new <name>          # Scaffold a test file
testerkit serve [--reload]         # Operator UI
testerkit runs / show <id>         # Results
testerkit asset list / show        # Instrument inventory
testerkit mcp serve                # MCP server
testerkit setup <tool>             # AI tool integration
```

## Docs

- [Quickstart](./docs/get-started/quickstart.md) — First project in 5 minutes
- [Overview](./docs/get-started/index.md) — What TesterKit is and how things connect
- [Reference](./docs/reference/index.md) — Every command, option, file and function

## License

Apache 2.0
