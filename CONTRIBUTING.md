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
│  │             │    │  (hooks)    │    │  verify, logger, spec)  │  │
│  └─────────────┘    └─────────────┘    └─────────────────────────┘  │
│         │                  │                        │                │
│         ▼                  ▼                        ▼                │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐  │
│  │  Instruments│◀───│   Config    │───▶│   Data Models           │  │
│  │  (drivers)  │    │  (YAML +    │    │   (Measurement,         │  │
│  │             │    │   Pydantic) │    │    TestRun, etc.)       │  │
│  └─────────────┘    └─────────────┘    └─────────────────────────┘  │
│                                                     │                │
│                                                     ▼                │
│                                        ┌─────────────────────────┐  │
│                                        │   Storage Backend       │  │
│                                        │   (Parquet files)       │  │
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

1. **Two Abstraction Levels**: Users get the simple pytest-native fixtures (`context`, `verify`, `logger`, `spec`). Test architects can construct a `TestHarness` directly for full control (non-pytest runners, custom flow).

2. **Configuration-Driven**: Test behavior (vectors, limits, retries) lives in YAML, not code. This enables non-developers to modify tests.

3. **Hierarchical Context**: Data flows through Run → Step → Vector scopes with inheritance.

4. **AI-Ready, Not AI-Dependent**: We expose MCP tools and HTTP APIs for external agents, but the platform never calls LLMs itself.

---

## Core Abstractions

### The Context Hierarchy

The `Context` class (`testerkit/execution/harness.py`) is the user-facing API for test functions. It provides scoped inheritance:

```
Run Context          (session-wide metadata)
    │
    └── Step Context     (per-test function)
            │
            └── Vector Context   (per-parameter-set)
```

**Key methods:**
```python
class Context:
    # Configure inputs (stored in the nested `inputs` list at rest)
    def configure(key: str, value: Any, *, unit: str | None = None) -> None
    def get_param(key: str, default=None) -> Any

    # Record observations (stored in the nested `outputs` list at rest)
    def observe(key: str, value: Any, ...) -> None
    def get_observation(key: str, default=None) -> Any

    # Change detection for optimized loops
    def changed(key: str) -> bool

    # Access resolved limits
    def get_limit(name: str) -> Limit | None

    # Properties for bulk access
    @property inputs -> dict[str, Any]   # Merged with parent chain
    @property outputs -> dict[str, Any]  # Merged with parent chain
```

**Parent chain lookup**: When you call `context.get_param("temperature")`, it searches the current context first, then walks up the parent chain (vector → step → run) until it finds a value.

### Vector vs Context

Test vectors are defined in config and drive test looping. They are a subset of the context a test receives.

- **Vector** (`testerkit/execution/vectors.py`): A dict subclass representing one parameter set from config. The harness expands and iterates over these internally.
- **Context** (`testerkit/execution/harness.py`): The user-facing API that test functions receive. Contains vector params plus inherited run/step data, observations, and access to limits.

When using the pytest-native `context` fixture, you get a fully-populated `Context` for the active vector. When using `TestHarness` directly, you iterate `Vector` objects and must use `run_vector()` to construct each vector-level context (which auto-populates vector params into it).

### TestHarness

The `TestHarness` class (`testerkit/execution/harness.py`) is the core orchestration engine. It:

1. **Expands vectors** from config (part, zip, nested, range)
2. **Manages iteration** with `changed()` tracking across vectors
3. **Handles retries** at the vector level
4. **Resolves limits** from config, spec references, or callables
5. **Records measurements** with automatic limit checking
6. **Manages mock configuration** per-vector

**Key methods:**
```python
class TestHarness:
    # Properties
    @property vectors -> list[Vector]        # Expanded vectors
    @property context -> Context             # Current active context
    @property current_vector -> Vector|None  # During iteration

    # Vector execution
    @contextmanager
    def run_vector(vector: Vector) -> Iterator[TestVector]

    def run_with_retry(vector: Vector, test_fn: Callable) -> TestVector
    def run_all(test_fn: Callable, step_name: str) -> TestStep

    # Measurement
    def measure(name: str, value: float, limit: Limit = None) -> Measurement

    # Limit resolution (internal, but accessible via context.get_limit)
    def _resolve_limit(name: str) -> Limit | None

    # Prompts
    def prompt(message: str, prompt_type: str = "confirm") -> Any
```

### pytest-native Fixtures

The pytest plugin (`testerkit/pytest_plugin.py`) exposes the user-facing API
as a set of fixtures. A test function's signature declares which it wants:

- `context` — current-vector `Context` (params, observations, change tracking)
- `verify` — `verify(name, value)` shortcut that resolves a limit from sidecar
  YAML / part spec and records a checked measurement
- `logger` — `TestRunLogger` for `measure(name, value, limit=...)` and
  `record(...)` when you need full control
- `part` — the session's `PartDefinition` (or `None` when no part is selected)

Vector expansion is driven by `@pytest.mark.parametrize` and/or sidecar
`vectors:` blocks in `test_<name>.yaml`. Limit resolution chain is:
explicit `limit=` → sidecar `limits:` entry (flat or condition-indexed
via `when:`) → active part spec → unchecked.

### Data Models

The result hierarchy (`testerkit/data/models.py`):

```
TestRun
├── id, started_at, ended_at
├── uut: UUT (serial, part_number, revision)
├── station_definition, operator_id, etc.
├── outcome: Outcome (passed/failed/skipped/errored/terminated/aborted/done)
└── steps: list[TestStep]
        ├── name, description
        ├── outcome
        └── vectors: list[TestVector]
                ├── index, params, observations
                │   (written at rest as nested `inputs` / `outputs`)
                ├── outcome
                └── measurements: list[Measurement]
                        ├── name, value, unit
                        ├── limit_low, limit_high, limit_nominal
                        ├── outcome
                        └── characteristic, spec_ref (traceability)
```

**Key model: `Measurement`**
```python
class Measurement:
    name: str
    step_path: str | None
    value: float | None
    unit: str | None
    limit_low: float | None
    limit_high: float | None
    limit_nominal: float | None
    outcome: Outcome | None
    characteristic: str | None      # Characteristic ID in the part spec
    spec_ref: str | None            # Human-readable spec reference
    limit_comparator: str | None
    timestamp: datetime | None
    uut_pin: str | None             # UUT pin measured
    instrument_role: str | None     # Instrument role used
    instrument_channel: str | None  # Instrument channel used
    fixture_connection: str | None  # Fixture connection used

    def check_limit() -> Outcome  # Evaluates value against limits
```

### Limit Resolution

Limits can come from multiple sources. Resolution order in `TestHarness._resolve_limit()`:

1. **Per-vector `_limits`** entry for the measurement name
2. **Direct Limit object** in config
3. **MeasurementLimitConfig** with direct values (low/high/nominal)
4. **Spec reference** → resolves via `PartContext`
5. **PartContext lookup** → characteristic name matches measurement name

**Callable limits** enable dynamic limits based on current vector:
```yaml
limits:
  output_voltage:
    callable: "Limit(low=ctx.get_param('vin') * 0.65, high=ctx.get_param('vin') * 0.68, unit='V')"
```

### PartContext (Spec-Driven Testing)

`PartContext` (`testerkit/parts/context.py`) bridges part specifications and test execution:

```python
class PartContext:
    part: PartDefinition    # Loaded part spec
    fixture: FixtureDefinition|None   # Fixture routing
    default_guardband_pct: float  # Default tightening

    @classmethod
    def from_file(...) -> PartContext
    def get_limit(char_id: str, guardband_pct=None, comparator=None,
                  limit_low=None, limit_high=None, **conditions) -> Limit
    def get_pin_info(char_id: str) -> dict  # For traceability
    def get_all_characteristics_for_pin(pin_id: str) -> list[str]
    def list_characteristics() -> list[str]
    def list_pins() -> list[str]
```

**Limit derivation** handles:
- Condition matching (temperature, load, etc.)
- Guardband application (tightens limits by %)
- Spec reference generation for traceability

---

## Data Flow

### Test Execution Flow

```
1. pytest starts
   └── pytest_configure() registers markers

2. Session starts
   ├── logger fixture creates TestRunLogger
   ├── instruments fixture connects to hardware (or mocks)
   └── spec_context fixture loads part spec

3. Each parametrize case / vector
   ├── pytest_runtest_call opens a logger step
   ├── context / verify / logger / spec fixtures resolve
   ├── Active vector params pushed into ContextVars
   ├── Test body runs — verify(name, value) calls:
   │   ├── Resolve limit (sidecar → part spec → unchecked)
   │   ├── logger.measure() creates Measurement
   │   ├── measurement.check_limit()
   │   └── Append to current TestVector
   │
   └── pytest_runtest_call closes the step; outcome rolls up

4. Session ends
   ├── logger.finalize() completes TestRun
   └── ParquetBackend.save_test_run() writes results
```

### Measurement Recording Flow

```
Test function returns value(s)
        │
        ▼
TestHarness._record_result()
        │
        ├── dict → multiple measurements
        ├── tuple → named measurement
        └── value → measurement with step name
                │
                ▼
        TestHarness.measure()
                │
                ├── Resolve limit (_resolve_limit)
                ├── Create Measurement object
                ├── measurement.check_limit()
                └── Append to current TestVector
```

### Context Inheritance Flow

```
Context created for vector
        │
        ├── Parent = step context (or run context)
        ├── Prev = previous vector context (for changed())
        └── Harness = TestHarness reference (for get_limit())
                │
                ▼
        Vector params → context._inputs
                │
                ▼
        context.get_param("key") checks:
        1. This context._inputs
        2. Parent context._inputs (recursive)
        3. Return default
```

---

## Module Guide

### testerkit/execution/

The core test execution engine.

| File | Purpose |
|------|---------|
| `plugin.py` | pytest plugin - fixtures, hooks, CLI options |
| `harness.py` | TestHarness + Context classes |
| `vectors.py` | Vector expansion (part, zip, nested, range) |
| `decorators.py` | @measure decorator + current-logger ContextVar helpers |
| `logger.py` | TestRunLogger for accumulating results |
| `runner.py` | Async subprocess runner for UI |

**Entry point**: `plugin.py` registers with pytest and provides fixtures that create harnesses and loggers.

### testerkit/config/

Configuration models and loading.

| File | Purpose |
|------|---------|
| `models.py` | Pydantic models: Limit, Specification, RetryConfig, etc. |
| `loader.py` | YAML loading and test config resolution |

**Key models**:
- `Limit` - Test limit with unit and spec reference
- `MeasurementLimitConfig` - Flexible limit configuration (direct, ref, callable)
- `RetryConfig` - Retry behavior settings
- `VectorConfig` - Vector expansion configuration

### testerkit/data/

Data models and storage backends.

| File | Purpose |
|------|---------|
| `models.py` | TestRun, TestStep, TestVector, Measurement, Outcome |
| `backends/parquet.py` | Parquet file storage |

**Parquet schema**: Results are written as `run`, `step` and `vector` rows (`record_type`) with nested `inputs`, `outputs` and `measurements` lists.

### testerkit/instruments/

Instrument drivers and mocks.

| File | Purpose |
|------|---------|
| `base.py` | Abstract Instrument base class |
| `visa.py` | VisaInstrument for SCPI instruments |
| `dmm.py`, `psu.py`, `eload.py`, `scope.py` | Concrete drivers |
| `mocks.py` | Generic Mock factory |

**Mock system**: `Mock(DMM, measure_voltage=3.3)` creates a mock that inherits from DMM, passes isinstance checks, and returns configured values.

### testerkit/parts/

Part specification system.

| File | Purpose |
|------|---------|
| `context.py` | PartContext for spec-driven testing |
| `folder.py` | Part folder create/load operations |
| `loader.py` | YAML loading for part specs |

The part models (`PartDefinition`, `PartCharacteristic`, `Pin`) live in `testerkit/models/part.py`.

### testerkit/mcp/

MCP server for AI integration.

| File | Purpose |
|------|---------|
| `server.py` | FastMCP server definition |
| `tools.py` | Tool implementations (testerkit, discover, match, run, open) |

### testerkit/ui/

NiceGUI operator interface.

| Directory | Purpose |
|-----------|---------|
| `pages/` | Dashboard, launch, results, live views |
| `shared/` | Layout, components, dialogs |
| `static/` | CSS assets |

### testerkit/api/

HTTP API endpoints.

| File | Purpose |
|------|---------|
| `app.py` | FastAPI + NiceGUI app factory |
| `models.py` | API request/response models |

---

## Extension Points

### Adding a New Instrument Driver

1. Create `testerkit/instruments/new_instrument.py`:
```python
from testerkit.instruments.visa import VisaInstrument

class NewInstrument(VisaInstrument):
    def measure_something(self) -> float:
        return float(self.query("MEAS:SOMETHING?"))

    def set_something(self, value: float) -> None:
        self.write(f"SOMETHING {value}")
```

2. Register SCPI mapping for mocks in `mocks.py`:
```python
_register_scpi_mapping(
    NewInstrument,
    {
        "measure_something": ["MEAS:SOMETHING?"],
        "something": ["MEAS:SOMETHING?"],  # Alias
    },
)
```

3. Add to driver lookup in `plugin.py`:
```python
def _get_driver_class(instrument_type: str):
    from testerkit.instruments import NewInstrument
    drivers = {
        # ...
        "new_instrument": NewInstrument,
    }
```

### Adding a New Vector Expansion Mode

1. Add expansion function in `vectors.py`:
```python
def expand_custom(config: dict) -> list[Vector]:
    # Your expansion logic
    result = []
    for i, params in enumerate(your_expansion):
        v = Vector(params)
        v["_index"] = i
        if i > 0:
            v["_prev"] = result[i - 1]
        result.append(v)
    return result
```

2. Register in `expand_vectors()`:
```python
if expand_mode == "custom":
    return expand_custom(config)
```

### Adding a New Storage Backend

1. Create `testerkit/data/backends/new_backend.py`:
```python
class NewBackend:
    def save_test_run(self, test_run: TestRun) -> str:
        # Save and return ID/path
        pass

    def load_test_run(self, run_id: str) -> TestRun:
        pass

    def list_runs(self, limit: int = 100) -> list[dict]:
        pass
```

2. Use your backend in plugin.py or configure it via settings.

### Adding MCP Tools

1. Add tool implementation in `mcp/tools.py`:
```python
def new_tool_impl(arg1: str, arg2: int) -> dict[str, Any]:
    # Implementation
    return {"result": "..."}
```

2. Register in `mcp/server.py`:
```python
@mcp.tool(name="testerkit_new")
def new_tool(arg1: str, arg2: int) -> dict[str, Any]:
    """Tool description for AI agents."""
    return new_tool_impl(arg1, arg2)
```

---

## Development Workflow

### Setup

```bash
# Clone and install with all optional extras (pyright needs these installed
# to resolve imports for the exporters, transports, grafana, etc.)
git clone <repo>
cd testerkit
uv sync --all-extras

# Install the pre-commit hooks once per clone. Hooks run ruff check,
# ruff format, pyright, and a handful of safety checks on every commit.
uv run pre-commit install

# Run tests
pytest

# Run with coverage
pytest --cov=testerkit

# Lint, format, type-check (all run by the pre-commit hook too)
uv run ruff check .
uv run ruff format .
uv run pyright

# Run all pre-commit hooks manually across the repo
uv run pre-commit run --all-files
```

### Testing Your Changes

**Unit tests**: Add to `tests/` directory
```bash
pytest tests/test_your_feature.py -v
```

**Demo tests** (with mock instruments):
```bash
cd demo
pytest tests/ --station=demo_station_001 --mock-instruments -v
```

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
5. **YAML for config**: Human-editable configuration stays in YAML files

### Common Patterns

**Context manager for resources**:
```python
with harness.run_vector(vector) as tv:
    # Vector execution
    harness.measure("name", value)
```

**Limit resolution with fallback**:
```python
limit = context.get_limit("measurement_name")
if limit:
    # Use limit
else:
    # No limit configured
```

**Mock value configuration**:
```python
# Per-vector in config.yaml
vectors:
  - vin: 5.0
    _mocks:
      dmm.measure_voltage: 3.3
```

### Debugging Tips

1. **Check vector expansion**: Print `harness.vectors` to see expanded params
2. **Trace limit resolution**: Add logging to `_resolve_limit()`
3. **Mock behavior**: Check `mock.mock_write_log` for SCPI commands sent
4. **Context inheritance**: Print `context.params` at each level

---

## Questions?

- Check existing tests in `tests/` for usage examples
- The `examples/` directory has complete working examples (three tiers: `01-bringup`, `02-station`, `03-profiles`)
- Open an issue for design questions
