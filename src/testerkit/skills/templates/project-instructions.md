# TesterKit — Hardware Test Platform

TesterKit is a Python-native hardware test platform for the AI-assisted era. It provides the infrastructure layer for hardware testing — configuration management (parts, stations, fixtures, profiles), instrument discovery and access (via PyVISA/PyMeasure), structured test data storage (Parquet), and AI tool integration (MCP server). Tests are standard pytest functions; TesterKit adds the hardware-specific context, data pipeline, and operator UI. Data flows from YAML config → pytest execution → Parquet results → reports/analytics.

## Folder Convention

Entity-aligned folders contain YAML configuration files:
- `parts/` — UUT specifications, characteristics, and limits
- `stations/` — Bench configurations (instruments + roles); a station can build on another with `base:`
- `fixtures/` — UUT-pin to instrument-channel routing
- `profiles/` — Named bundles of session-level overrides (limits, sweeps, fixture, stations)
- `instruments/` — Instrument capability definitions

Code folders contain Python scripts:
- `tests/` — pytest test files
- `drivers/` — Custom instrument drivers (if needed)

## Common Commands

For a terminal. Where a `testerkit_*` tool does the same, use the tool if you have it.

```bash
pytest                            # Run tests
pytest --mock-instruments         # Run with mock instruments (precedence: CLI > TESTERKIT_MOCK_INSTRUMENTS env > testerkit.yaml mock_instruments: > false)
pytest --station-definition=my_bench         # Run against specific station (id or YAML path)
pytest --test-profile=production  # Apply a named profile

testerkit init [name] [--tier bringup|bench|factory]  # Scaffold a new project (skip-if-exists)
testerkit test new <name>             # Scaffold tests/test_<name>.py from your station
testerkit validate [paths] [--json]   # Validate YAML config files
testerkit serve                       # Operator UI (localhost:8000)
testerkit serve --reload              # Dev mode with auto-reload
testerkit runs [--json]               # List recent test runs
testerkit show <run_id> [--json] [-f html|pdf|json|csv]  # Run details / print JSON / report file
testerkit history <run_id> [--json]   # Why a reading failed: the same reading in every other run
testerkit metrics yield [--json]      # Yield / pareto / ppk / trend / retest / time-loss (see `testerkit metrics --help`)
testerkit discover [--json]           # Scan for instruments
```

## YAML Configuration

All configuration uses YAML files with Pydantic validation. Edit YAML directly or use the operator UI (`testerkit serve`).

- **Parts** define what you're testing: characteristics, limits, pin map
- **Stations** define your bench: which instruments, what roles they play; `base:` builds on another station definition
- **Fixtures** map UUT pins to instrument channels; `stations: [...]` lists the station definitions the fixture may run on (checked at session start)
- **Profiles** set a scenario's phase, sequence, fixture and stations and override steps — one file per scenario, picked by name (`--test-profile production`)

## Writing Tests

Tests are plain pytest functions. **Start with zero config** — the plugin always
provides these verbs; no YAML, station, or part spec is required to begin. The verbs:

- `observe(name, value)` — record a reading (characterization / setup readouts). Never judges.
- `verify(name, value, limit=...)` — judge a measurement against a limit. **Give it a
  limit** — pass it inline (below), with a `testerkit_limits` marker, or supply it from a part
  spec. A limit in the call is a default: a sequence or profile that sets one replaces it. `verify` with no limit judges nothing: the reading is saved as `done`, with a warning, and in a phase that requires limits the step is an error.
- `measure` / `stream` — record-only variants (bare value / streaming samples).

Simplest passing test — **no config at all** (`testerkit init <name> --tier bringup` writes one
test with its limit inline as a `testerkit_limits` marker, mock `dmm` / `psu` fixtures in
`tests/conftest.py`, and `testerkit.yaml` with `mock_instruments: true`):

```python
def test_output_voltage(verify) -> None:
    """Judge a reading against an inline limit — no station or part spec needed."""
    verify("output_voltage", 3.3, limit={"low": 3.0, "high": 3.6, "unit": "V"})

def test_rail_readout(observe) -> None:
    observe("rail_voltage", 3.28)  # record-only; no limit needed
```

**Instruments are opt-in.** Fixtures like `psu`/`dmm` are **not** built in — they come from an
active **station**'s `instruments:` map, or from the mock-instrument `conftest.py` that
`testerkit init --tier bringup` scaffolds. `--mock-instruments` swaps mock drivers in for a station's
declared roles; it does **not** invent `psu`/`dmm`. With a station (or the bringup scaffold):

```python
def test_output_voltage(verify, psu, dmm) -> None:
    psu.set_voltage(3.3)
    psu.enable_output()
    verify("output_voltage", float(dmm.measure_dc_voltage()),
           limit={"low": 3.0, "high": 3.6, "unit": "V"})
```

**Grow as needed** — a station, a part spec, or a profile only when the
request calls for it.

## Agent Skills

TesterKit ships Agent Skills — your assistant loads them automatically based on what
you're asking for. Reach for:

- `testerkit-tests` — test / measure / log a value (the front door; simple → advanced)
- `testerkit-stations` — set up a bench / wire an instrument
- `testerkit-parts` — spec a part's characteristics and limits
- `testerkit-mocks` — run without hardware
- `testerkit-profiles` — different limits/behavior per phase (dev vs production)
- `testerkit-sites` — test multiple units in parallel
- `testerkit-capture` — capture a waveform or file during a test
- `testerkit-data` — read/query/export runs, steps, measurements, channels, files
- `testerkit-analysis` — yield / Ppk / Pareto / trend metrics
- `testerkit-debug` — figure out why a run failed
- `testerkit-interactive` — guided/conversational test-writing on-ramp
- `testerkit-datasheets` — import a datasheet PDF into a catalog entry or part spec

## AI Agent Integration

**Use the `testerkit_*` tools when you have them. Without them, use the command line with `--json`.** If your tools are loaded on demand, search for `testerkit` first. On the command line, most commands that read or list something accept `--json` for machine-readable output, such as `runs`, `history`, `validate`, `discover`, `metrics yield`, `profile show`, `prompts list` and `show`.

**MCP tools**:
- `testerkit_project` — CRUD on stations, parts, sequences, fixtures, instruments, assets and profiles (list also takes `run`; save also takes `test`). Catalog entries are not `testerkit_project` types
- `testerkit_schema` — JSON Schema for a YAML type (call before generating any YAML)
- `testerkit_open` — URL to view an entity in the browser
- `testerkit_discover` — Discover instruments on VISA / NI / Serial / LXI buses
- `testerkit_match` — Check whether a station can test a part
- `testerkit_run` / `testerkit_run_status` — Start a run (returns `{run_id, status}` at once) and poll its progress
- `testerkit_prompts` — The project's open prompts (list / get / answer). Relay each prompt to the user and answer with what they said; send `answered_by="agent_relayed"` with it, or `answered_by="agent"` for an answer you chose yourself (refused where the phase has `require_operator_answers`, on in every phase but `development` by default). A `testerkit_run` that sends `inputs`, a serial number or a part number also sends `relayed`: the names of those the user named or said yes to, `[]` if none
- `testerkit_runs` / `testerkit_steps` / `testerkit_metrics` — Runs and steps tables; yield / pareto / ppk / trend / retest / time-loss analytics
- `testerkit_history` — The evidence for why a reading failed: every reading like it with what was recorded, to find the cause from
- `testerkit_events` / `testerkit_sessions` / `testerkit_channels` / `testerkit_files` — Event log, sessions, channel data, and FileStore artifacts

**Reading test data** — ALWAYS go through a purpose-built surface: the `testerkit_runs` /
`testerkit_steps` / `testerkit_history` / `testerkit_metrics` MCP tools; without them, `testerkit runs` /
`testerkit show <run_id> --json` / `testerkit history <run_id>`; in a script, the Query API
(`RunsQuery` / `StepsQuery` / `MeasurementsQuery`). **NEVER read `data/**/*.parquet` or `data/*/_index.*.duckdb`
directly** — that layout is internal and content-addressed (the fingerprint in
an index filename is a schema hash that renames on any version bump), so a
hand-rolled parquet/DuckDB reader breaks silently on upgrade. The `testerkit-data`
skill covers every read surface.
