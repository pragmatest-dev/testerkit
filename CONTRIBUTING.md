# Contributing to TesterKit

This guide is for developers who want to contribute to TesterKit itself. It provides a deep-dive into the architecture, key abstractions, and how the major systems interact.

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Core Abstractions](#core-abstractions)
3. [Data Flow](#data-flow)
4. [Module Guide](#module-guide)
5. [Extension Points](#extension-points)
6. [Development Workflow](#development-workflow)

---

## Architecture Overview

TesterKit is a **hardware test platform** organized into distinct subsystems:

```
┌─────────────────────────────────────────────────────────────────────┐
│                          Test Execution                              │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐  │
│  │   pytest    │───▶│   plugin    │───▶│  fixtures (context,     │  │
│  │             │    │  (hooks)    │    │  verify, measure, part) │  │
│  └─────────────┘    └─────────────┘    └─────────────────────────┘  │
│         │                  │                        │                │
│         ▼                  ▼                        ▼                │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐  │
│  │ Instruments │◀───│   Config    │───▶│   Data Models           │  │
│  │ (your       │    │  (YAML +    │    │   (Measurement,         │  │
│  │  drivers)   │    │   Pydantic) │    │    TestRun, etc.)       │  │
│  └─────────────┘    └─────────────┘    └─────────────────────────┘  │
│                                                     │                │
│                                                     ▼                │
│                                        ┌─────────────────────────┐  │
│                                        │   Event log → parquet   │  │
│                                        │   (service-written)     │  │
│                                        └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                          AI Integration                              │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐  │
│  │ MCP Server  │    │  HTTP API   │    │   Skills (prompts)      │  │
│  │  (tools)    │    │  (FastAPI)  │    │                         │  │
│  └─────────────┘    └─────────────┘    └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                          Operator UI                                 │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐  │
│  │  NiceGUI    │    │  Dashboard  │    │   Results Viewer        │  │
│  │  (pages)    │    │  + Launch   │    │                         │  │
│  └─────────────┘    └─────────────┘    └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

### Key Design Principles

1. **Fixtures first**: Test authors use the pytest-native fixtures (`context`, `verify`, `measure`, `part`). `TestHarness` (`execution/harness.py`) is the programmatic path for code that does not run under pytest; the pytest plugin does not construct it.

2. **Configuration-driven**: Loops (`sweeps:`), limits (`limits:`, with condition-indexed `bands:`), mocks and retries live in the sidecar YAML next to the test module, not in code. This lets non-developers change test behavior.

3. **Hierarchical context**: Data flows through run, step and vector scopes with inheritance.

4. **AI-ready, not AI-dependent**: We expose MCP tools and HTTP APIs for external agents, but the platform never calls LLMs itself.

5. **No bundled drivers**: TesterKit ships no instrument drivers. Station YAML names a driver by dotted import path (PyMeasure, PyVISA, vendor library, or your own class).

---

## Core Abstractions

### The Context Hierarchy

The `Context` class (`testerkit/execution/harness.py`) is the object the `context` fixture hands to a test. It provides scoped inheritance:

```
Run Context          (session-wide)
    │
    └── Step Context     (per-test function)
            │
            └── Vector Context   (per-parameter-set)
```

**Key members:**
```python
class Context:
    # Inputs: stored in this scope's `_params`
    def configure(key: str, value: Any, *, unit: str | None = None) -> None
    def get_param(key: str, default=None) -> Any

    # Observations: stored in this scope's `_observations`
    def observe(key: str, value: Any, ...) -> None
    def get_observation(key: str, default=None) -> Any

    # Change detection and previous-vector lookup for loops
    def changed(key: str) -> bool
    def last(key: str, default=None) -> Any

    # Judge or record a scalar
    def verify(name: str, value, ...) -> Measurement
    def measure(name: str, value, limit=None, *, characteristic=None,
                namespace=None, unit=None) -> Measurement

    # Resolved limit by measurement name (needs a TestHarness; None without one)
    def get_limit(name: str) -> Limit | None

    # Properties (parent-merged unless noted)
    @property params -> dict[str, Any]
    @property observations -> dict[str, Any]
    @property configured_params -> dict[str, Any]   # configure() only, no sweep seeds
    @property limits -> LimitsView                  # raw merged limits for the test
    @property characteristics -> tuple[str, ...]
    @property run, station, part                    # active TestRun / StationDefinition / PartDefinition
```

At rest, `params` are written as the nested `inputs` list and `observations` as the nested `outputs` list (see [Data Models](#data-models)).

**Parent chain lookup**: `context.get_param("temperature")` checks this scope's `_params`, then walks up the parent chain (vector, step, run) until it finds the key.

### Vector vs Context

- **Vector** (`testerkit/execution/vectors.py`): a `dict` subclass for one expanded parameter set. `Vector.params()` returns the non-`_`-prefixed keys; `Vector.changed(key)` compares against the previous vector. Used by `TestHarness` and the `vectors` fixture.
- **Context** (`testerkit/execution/harness.py`): what a test receives. Holds the vector's params plus inherited run/step data, observations and access to limits.

Under pytest, loops are declared as `sweeps:` in the sidecar (or `@pytest.mark.parametrize`). The plugin turns each `sweeps:` entry into a `parametrize` call (`pytest_plugin/sweeps.py`), so each vector is one pytest case. A test that takes the `vectors` fixture runs as one case and iterates the matrix itself.

### TestHarness

`TestHarness` (`testerkit/execution/harness.py`) is the programmatic orchestrator for runs that do not go through the pytest plugin. Its constructor is:

```python
TestHarness(config=None, logger: RunScope | None = None, step_name="test",
            retry: RetryConfig | None = None, limits=None,
            part_context: PartContext | None = None, instruments=None,
            mock_instruments=False, channel_store=None, session_id=None)
```

`config` is a mapping with `vectors`, `retry`, `limits` and `mocks` keys. It:

1. Expands `config["vectors"]` via `expand_vectors()` (see [Vector expansion](#adding-a-new-vector-expansion-mode)).
2. Iterates vectors with `changed()` tracking (`run_vector`, `run_with_retry`, `run_all`, `step`).
3. Retries at the vector level (`RetryConfig`).
4. Resolves limits for `harness.measure()` and `Context.get_limit()` (`_resolve_limit`).
5. Applies per-vector mock config.
6. Shows operator prompts (`prompt`).

### pytest-native Fixtures

The pytest plugin is the package `testerkit/pytest_plugin/`:

| File | Contents |
|------|----------|
| `__init__.py` | Fixtures: `context`, `verify`, `measure`, `observe`, `stream`, `limits`, `vectors`, `prompt`, `part`, `instruments`, `instrument`, `uut`, `pins`, `routes`, `connections`, `sync`, plus the private session fixture `_run_scope` |
| `hooks.py` | `pytest_addoption` (CLI flags), `pytest_configure`, collection hooks, `pytest_runtest_call` (opens and closes the step), `pytest_sessionstart` / `pytest_sessionfinish` |
| `autouse.py` | Autouse fixtures that push sweep params, marker payloads and mocks into per-test state |
| `markers.py` | Applies sidecar/profile entries as markers; refuses inline marker stacking |
| `sweeps.py` | `sweeps:` entry to `parametrize` arguments |
| `retry.py`, `helpers.py` | `testerkit_retry` translation; station/fixture/part file lookup |

The fixtures a test is most likely to name:

- `context`: the current-vector `Context` (params, observations, change tracking)
- `verify(name, value, limit=None, *, characteristic=None, namespace=None, unit=None)`: resolves a limit, records a measurement, raises `LimitFailure` on FAIL. Raises `MissingLimitError` when no limit resolves, unless the active profile sets `verify_requires_limit: false` (then it records with `Outcome.DONE`).
- `measure(name, value, limit=None, characteristic=None, namespace=None, unit=None)`: records without judging (`Outcome.DONE`); never raises on a missing limit.
- `part`: the session's `PartDefinition`, or `None` when no part is selected.

`RunScope` (`testerkit/execution/run_scope.py`) is the run controller behind them. The autouse session fixture `_run_scope` builds it, and `verify` / `measure` / `observe` route into `RunScope.measure()` and friends.

Limit resolution chain (`_resolve_measurement_limit` in `run_scope.py`):

1. Explicit `limit=` (the function also has an inline `low`/`high`/`nominal` branch, but no caller reaches it). `verify` drops the call's limit first when a sequence or profile states one, or `null`, for the name (Y289)
2. Merged inline-marker / sidecar / profile `limits:` entry. `resolve_limit()` (`execution/sidecar.py`) walks `bands:` in order, takes the first whose `when:` matches the active vector params, and otherwise uses the entry's own fields as the catch-all.
3. Active part context, by measurement name (`PartContext.get_limit`)
4. None — `measure` records unchecked; `verify` raises `MissingLimitError` unless the profile sets `verify_requires_limit: false`

### Data Models

The result hierarchy (`testerkit/data/models.py`):

```
TestRun
├── id, session_id, started_at, ended_at
├── uut: UUT (serial, part_number, revision, lot_number)
├── part_definition, station_definition, station_hostname, operator_id, etc.
├── outcome: Outcome (passed/failed/skipped/errored/terminated/aborted/done)
└── steps: list[TestStep]
        ├── name, description
        ├── outcome
        └── vectors: list[TestVector]
                ├── index, params, observations
                │   (written at rest as nested `inputs` / `outputs`)
                ├── retry, max_retries, outcome
                └── measurements: list[Measurement]
                        ├── name, value, unit
                        ├── limit_low, limit_high, limit_nominal
                        ├── outcome
                        └── characteristic, spec_ref (traceability)
```

**Key model: `Measurement`**
```python
class Measurement(BaseModel):
    name: str
    step_path: str = ""
    value: float | None
    unit: str | None = None
    limit_low: float | None = None
    limit_high: float | None = None
    limit_nominal: float | None = None
    outcome: Outcome | None = None
    characteristic: str | None = None   # Characteristic ID in the part spec
    spec_ref: str | None = None         # Human-readable spec reference
    limit_comparator: str | None = None
    timestamp: datetime                 # UTC now at creation
    uut_pin: str | None = None          # UUT pin measured
    instrument_role: str | None = None
    instrument_channel: str | None = None
    fixture_connection: str | None = None

    def check_limit() -> Outcome  # Evaluates value against limits
```

**Limit models** (`testerkit/models/test_config.py`): `Limit` (`low`, `high`, `nominal`, `unit`, `characteristic`, `spec_ref`, `comparator`) is the resolved limit. `MeasurementLimitConfig` is one raw `limits:` entry. It carries `when:` and `bands:` (condition-indexed), direct `low`/`high`/`nominal`, `characteristic`, `tolerance_pct` / `tolerance_abs`, `guardband_pct`, `lookup`, `steps` and `callable`. `RetryConfig` has `max_retries`, `delay`, `on`. Sidecar shape is `SidecarConfig` / `TestEntry` (`limits`, `sweeps`, `mocks`, `characteristics`, `connections`, `retry`, `prompts`, `runner`, nested `tests`).

### PartContext

`PartContext` (`testerkit/parts/context.py`) turns a `PartDefinition` into limits:

```python
class PartContext:
    part: PartDefinition
    fixture: FixtureDefinition | None
    default_guardband_pct: float

    @classmethod
    def from_file(spec_path, fixture=None, guardband_pct=0.0) -> PartContext
    def get_limit(char_id: str, guardband_pct=None, comparator=None,
                  limit_low=None, limit_high=None, **conditions) -> Limit  # KeyError if unknown
    def get_pin_info(char_id: str) -> dict
    def get_all_characteristics_for_pin(pin_id: str) -> list[str]
    def list_characteristics() -> list[str]
    def list_pins() -> list[str]
```

`get_limit` matches the spec band for the given conditions, applies guardband, and stamps `characteristic` / `spec_ref` for traceability.

---

## Data Flow

### Test Execution Flow (pytest)

```
1. pytest starts
   └── pytest_configure() registers markers; pytest_sessionstart opens the session

2. Session fixtures
   ├── _run_scope (autouse) builds the RunScope and emits RunStarted
   ├── instruments connects hardware (or Mock instances under --mock-instruments)
   └── part loads the part definition

3. Each test case (one per sweep vector)
   ├── pytest_runtest_call opens a step
   ├── autouse fixtures push sweep params, limits and mocks into per-test state
   ├── Test body runs; verify(name, value):
   │   ├── resolves the limit (chain above)
   │   ├── RunScope.measure() creates the Measurement and emits an event
   │   └── raises LimitFailure on FAIL
   └── pytest_runtest_call closes the step; outcome rolls up

4. Session ends
   ├── RunScope.finalize() computes the run outcome and emits RunEnded
   └── The event log feeds the runs service, which writes the run's parquet
```

The pytest path writes results from events (`RunEnded` through the runs service to parquet). `ParquetBackend.save_test_run()` is not called by the plugin; the client (`testerkit/client.py`) uses it for results pushed through the simple API.

### Measurement Recording Flow

```
verify(...) / measure(...) / Context.verify / Context.measure
        │
        ▼
_perform_verify / _perform_measure     (execution/verify.py)
        │
        ├── verify only: _resolve_measurement_limit, _compute_outcome
        ▼
RunScope.measure()                     (execution/run_scope.py)
        │
        ├── auto-traceability from the active part (uut_pin, instrument_*, spec_ref)
        ├── Measurement appended to the current vector
        └── MeasurementRecorded event emitted
```

### Context Inheritance Flow

```
Context created for vector
        │
        ├── parent = step context (or run context)
        ├── prev   = previous vector context (for changed())
        └── harness = TestHarness (for get_limit(), may be None)
                │
                ▼
        sweep params → context._params
                │
                ▼
        context.get_param("key") checks:
        1. this context._params
        2. parent context._params (recursive)
        3. returns default
```

---

## Module Guide

### testerkit/execution/

Run-time state and execution.

| File | Purpose |
|------|---------|
| `run_scope.py` | `RunScope` (run controller: steps, vectors, measurements, `finalize`), `RunContext`, limit chain |
| `harness.py` | `TestHarness` + `Context` + `LimitsView` |
| `vectors.py` | `Vector` and `expand_vectors` (`product`, `zip`) |
| `verify.py` | `verify` / `measure` implementations, `LimitFailure`, `MissingLimitError` |
| `sidecar.py` | Sidecar loading (`<module>.yaml`), `merged_test_entry`, `resolve_limit` |
| `cascade.py` | Marker cascade: inline, then sidecar, then profile |
| `profiles.py` | Test profile merge |
| `mocks.py` | `install_mocks`: patches the `mocks:` entries onto fixtures |
| `session_scope.py`, `_state.py` | Session lifecycle; ContextVar-backed active state |
| `site_runner.py`, `sites.py` | Multi-site runs |
| `connections.py`, `uut_provider.py` | Fixture connections, UUT serial source |

### testerkit/pytest_plugin/

The pytest plugin package. See the file table under [pytest-native Fixtures](#pytest-native-fixtures).

### testerkit/models/

Pydantic models for YAML config and shared enums.

| File | Purpose |
|------|---------|
| `test_config.py` | `Limit`, `MeasurementLimitConfig`, `RetryConfig`, `SweepEntry`, `MockEntry`, `TestEntry`, `SidecarConfig`, `FixtureDefinition` |
| `part.py` | `PartDefinition`, `PartCharacteristic`, `Pin` |
| `station.py`, `instrument.py`, `asset.py` | Station, instrument and asset models |
| `project.py` | Project / profile config (`verify_requires_limit`; guardband comes from `--guardband` or a limit entry's own `guardband_pct`, not the profile) |
| `capability.py`, `catalog.py` | Capability and catalog models |

YAML is read and written through `testerkit/store.py`.

### testerkit/data/

Event log, stores, and storage backends.

| File | Purpose |
|------|---------|
| `models.py` | `TestRun`, `TestStep`, `TestVector`, `Measurement`, `Outcome`, `RunSummary` |
| `events.py`, `event_log.py` | Event types and the event log |
| `schemas.py` | Parquet row schema |
| `backends/parquet.py` | `ParquetBackend` |
| `backends/protocol.py` | `MeasurementWriter` protocol |

**Parquet schema**: a run is written as `run`, `step` and `vector` rows (`record_type`), with nested `inputs`, `outputs` and `measurements` lists.

### testerkit/instruments/

Instrument pool, proxies, routing and mocks. **No concrete drivers**: drivers are your own classes or third-party libraries, named by dotted path in station YAML.

| File | Purpose |
|------|---------|
| `lifecycle.py` | `load_driver_class`, `load_and_connect`, identity and calibration checks |
| `pool.py`, `proxy.py`, `routed_proxy.py` | `InstrumentPool` and the wrapper that emits instrument events |
| `route_manager.py`, `switch.py` | Fixture-connection routing through switches |
| `base.py`, `visa.py` | Optional base classes (`Instrument`, `VisaInstrument`) for authors who want them |
| `mocks.py` | `Mock`, `as_mock`, `MockCtrl` |
| `generic_*.yaml` | Generic instrument definitions (DMM, PSU, e-load, scope, SMU, function generator) |

**Mock system**: `Mock(cls, **values)` builds an instance that passes `isinstance(mock, cls)`. Every method is a no-op unless configured:

```python
from testerkit.instruments.mocks import Mock, as_mock

class DMM:
    def measure_voltage(self): ...
    def query(self, cmd): ...

dmm = Mock(DMM, measure_voltage=3.3, query={"MEAS:VOLT?": "3.3"})  # dict = lookup by first arg
dmm.measure_voltage()                                              # 3.3
as_mock(dmm).set_mock_value("measure_voltage", 5.0)                # MockCtrl control surface
```

### testerkit/parts/

| File | Purpose |
|------|---------|
| `context.py` | `PartContext` for spec-driven limits |
| `folder.py` | Part folder create/load |
| `loader.py` | Part driver resolution (`resolve_part_driver`, `load_part_driver`) |

### testerkit/mcp/

MCP server for AI integration.

| File | Purpose |
|------|---------|
| `server.py` | `create_mcp_server()`: registers every tool with `@mcp.tool(name="testerkit_...")`; `_marked()` wraps results so a definition problem is returned as a tool error |
| `tools.py` | Tool bodies: `*_tool` functions (`testerkit_tool`, `discover_tool`, `match_tool`, `run_tool`, `runs_tool`, ...) and query helpers |

### testerkit/ui/

NiceGUI operator interface: `pages/` (dashboard, launch, results, live, metrics, ...), `shared/` (layout and components), `static/`.

### testerkit/api/

| File | Purpose |
|------|---------|
| `app.py` | FastAPI + NiceGUI app factory (`create_app`) and `create_api_router` |
| `models.py` | API request/response models |
| `runner.py` | `TestRunner`: async subprocess runner the UI uses to launch pytest |

---

## Extension Points

### Adding an Instrument

TesterKit has no driver extension point to register into. Write the driver class in your project (or use PyMeasure / PyVISA / a vendor library) and name it in the station YAML as a dotted path. `load_driver_class()` in `instruments/lifecycle.py` imports it. Under `--mock-instruments`, `Mock` stands in, with values from the station's `mock_config:` or per-test `mocks:` entries.

### Adding a New Vector Expansion Mode

This applies to the `vectors:` config consumed by `expand_vectors()` (`TestHarness` and `Vector`). Pytest `sweeps:` entries go through `sweeps.py` into `parametrize` instead.

Existing modes are `product` and `zip` (`product` is the default once `expand:` or a nested `vectors:` is present; a dict with neither becomes a single vector), plus nested `vectors:` sub-blocks and range strings (`"start:stop:step"`). To add a mode, in `testerkit/execution/vectors.py`:

1. Write `_expand_custom(params: dict[str, list[Any]]) -> list[dict[str, Any]]`, next to `_expand_product` and `_expand_zip`.
2. Add a branch for it in `_expand_level`'s `if expand_mode == ...` dispatch, and update the error message listing valid modes.

`expand_vectors` adds `_index` / `_prev` through `_finalize`; your function returns plain dicts.

### Adding a New Storage Backend

The write contract is the `MeasurementWriter` protocol (`data/backends/protocol.py`):

```python
class NewWriter:
    def write_batch(
        self,
        batch: pa.RecordBatch,
        path: Path,
        *,
        file_metadata: dict[bytes, bytes] | None = None,
    ) -> Path: ...
```

The reference implementation, `ParquetBackend` (`data/backends/parquet.py`), exposes `save_test_run(test_run, instrument_records=None) -> Path`, `reconstruct_test_run(run_id) -> TestRun` and `list_runs(limit=50) -> list[RunSummary]`. The client calls `save_test_run` and `list_runs` (MCP and the station page also call `list_runs`; `reconstruct_test_run` has no callers today); the pytest plugin writes through events and the runs service. There is no backend setting that swaps `ParquetBackend` out; a new backend means changing the call sites.

### Adding MCP Tools

1. Add the tool body in `mcp/tools.py` as a `*_tool` function:
```python
def new_tool(arg1: str, arg2: int, project: str | None = None) -> dict[str, Any]:
    return {"result": "..."}
```

2. Register it inside `create_mcp_server()` in `mcp/server.py`, wrapping the result with `_marked`:
```python
@mcp.tool(name="testerkit_new")
def testerkit_new(arg1: str, arg2: int, project: str | None = None) -> dict[str, Any] | ToolResult:
    """Tool description for AI agents."""
    return _marked(new_tool(arg1, arg2, project))
```

Every MCP tool needs an equivalent HTTP endpoint (`api/app.py`).

---

## Development Workflow

Report a fault or propose a change with one of the [issue templates](.github/ISSUE_TEMPLATE/), and fill in the parts you know. Report a security problem as [SECURITY.md](SECURITY.md) says, not in an issue. Before you open a pull request, read [What a Commit Needs](#what-a-commit-needs).

### Setup

```bash
# Clone and install with all optional extras (pyright needs these installed
# to resolve imports for the exporters, transports, grafana, etc.)
git clone <repo>
cd testerkit
uv sync --all-extras

# Install the pre-commit hooks once per clone. Hooks run ruff check,
# ruff format, pyright, and a handful of safety checks on every commit.
# A commit that changes editors/vscode also runs the extension's tests, which need Node.js 22.
uv run pre-commit install

# Run tests
pytest

# Run the suite the way the commit hook does: 4 pytest-xdist workers
# sharing the one project data folder
pytest -q --benchmark-disable -n 4 --dist loadgroup

# Run with coverage
pytest --cov=testerkit

# Lint, format, type-check (all run by the pre-commit hook too)
uv run ruff check .
uv run ruff format .
uv run pyright

# Run all pre-commit hooks manually across the repo
uv run pre-commit run --all-files
```

### What a Commit Needs

A commit that changes code under `src/testerkit/` also changes something under `tests/`, something under `examples/` and `CHANGELOG.md`. If one of them stays as it is, the commit message says why. One line can name several:

```text
Tests: unchanged, <reason>
Examples, changelog: unchanged, <reason>
```

A docs page that describes the changed code changes too, or the message names the page:

```text
Docs: unchanged, <reason> (<page>)
```

The commit hooks check both and print the line to write. CI checks every commit of a pull request or of a push to `main`. Merge commits are not checked.

A docs page is checked against the code at the commit its sources file names under `Checked:`. This lists the pages whose code changed since then, the most changed lines first:

```bash
python scripts/check_docs_sources.py --review
```

Changes of only comments, docstrings or blank lines don't count.

### Testing Your Changes

**Unit tests**: Add to `tests/` directory
```bash
pytest tests/test_your_feature.py -v
```

**Example chapters** (mock instruments): `examples/` holds the working chapters, `01-vanilla` through `12-parallel-sites`. `tests/test_e2e/test_examples.py` runs the chapters listed in `CHAPTERS`, each from inside its own directory. The default `pytest` run (and CI) skips `tests/test_e2e` via `addopts`, so run it explicitly:
```bash
cd examples/05-part-spec
pytest --mock-instruments --uut-serial-number=test -q
```
The test sets `TESTERKIT_USE_AUTO_ANSWERS=1` so prompts do not block. Chapters `09-instrument-streaming` and `11-querying-data` are script examples, covered by `tests/test_e2e/test_example_scripts.py`. Run both with `uv run pytest tests/test_e2e/test_examples.py tests/test_e2e/test_example_scripts.py -o addopts="" -q`.

**Integration testing**:
```bash
# Start UI
testerkit serve --reload

# Run MCP server
testerkit mcp serve
```

### Code Style Guidelines

1. **Pydantic for config/data models**: All configuration and result structures use Pydantic
2. **Type hints everywhere**: Use type annotations, especially for public APIs
3. **Docstrings**: Google style, with Args/Returns/Raises sections
4. **No magic**: Prefer explicit over implicit. Configuration should be visible.
5. **YAML for config**: Human-editable configuration stays in YAML files, read and written through `testerkit/store.py`

### Common Patterns

**Record without judging** (the `measure` fixture):
```python
def test_characterize(measure, dmm):
    measure("vout", dmm.measure_dc_voltage())
```

**Limit lookup with fallback**:
```python
limit = context.get_limit("measurement_name")  # needs a TestHarness; None without one
if limit:
    ...  # use limit
else:
    ...  # no limit configured
```
In a pytest test, the `limits` fixture resolves only the merged marker / sidecar / profile limits — no part-spec fallback, so `limits["vout"]` raises `KeyError` where `verify` would still find a part-spec limit; `context.limits` returns the raw config entries unresolved.

**Per-test mock values** (sidecar `test_<name>.yaml`; `target` is `<fixture>.<attr>`, the rest is passed to `unittest.mock.patch.object`):
```yaml
tests:
  test_ovp_path:
    mocks:
      - {target: dmm.measure_dc_voltage, return_value: 4.5}
```

**Loops and condition-indexed limits** (sidecar):
```yaml
sweeps:
  - {vin: [3.3, 5.0]}
limits:
  vout:
    unit: V
    bands:
      - {when: {vin: 3.3}, low: 3.2, high: 3.4}
    low: 4.8        # catch-all when no band matches
    high: 5.2
```

### Debugging Tips

1. **Check vector expansion**: `expand_vectors(config["vectors"])` returns the `Vector` list; print `[v.params() for v in expand_vectors(config["vectors"])]`. For pytest sweeps, `pytest --collect-only -q` lists the generated cases.
2. **Trace limit resolution**: add logging in `_resolve_measurement_limit` (`execution/run_scope.py`) and `resolve_limit` (`execution/sidecar.py`).
3. **Mock behavior**: `as_mock(inst).mock_values` shows the configured values. Mocks do not record the calls made to them.
4. **Context inheritance**: print `context.params` and `context.observations` (parent-merged) at each level.
5. **What was written**: `testerkit show <run_id>` for a run; `testerkit_events` (MCP) or the Events page for the raw event log.

---

## Questions?

- Check existing tests in `tests/` for usage examples
- The `examples/` directory has complete working chapters (`01-vanilla` through `12-parallel-sites`)
- Open an issue for design questions
