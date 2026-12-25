# Quick Start

Requires Python 3.11 or newer. Run the commands inside a virtual environment (`python -m venv .venv`, then activate it) so `pip` installs into the project.

```bash
pip install testerkit
testerkit init my_project --tier bringup
cd my_project
pytest -v
```

```text
testerkit: results → data (local — remove data_dir from testerkit.yaml for global storage)
...
collecting ... collected 1 item

tests/test_example.py::test_rail_within_spec PASSED                      [100%]

============================== 1 passed in 0.06s ===============================
```

One test passed against a mock instrument. The measurement was checked against its limit and recorded under `data/`. No station, part or hardware is involved. The `results → data` line above appears because `testerkit.yaml` (shown below) sets `data_dir`; remove that key for global storage.

## What `init --tier bringup` wrote

```text
my_project/
├── testerkit.yaml       # project config
├── pyproject.toml
├── tests/
│   ├── conftest.py      # mock dmm and psu fixtures
│   └── test_example.py  # one test with its limit inline
├── data/                # created by the first pytest run (gitignored)
└── reports/             # generated reports (gitignored)
```

[`testerkit init`](../reference/cli.md#testerkit-init) also writes `README.md`, `.gitignore` and `.vscode/` with JSON schemas for editing TesterKit YAML.

`testerkit.yaml`:

```yaml
# testerkit.yaml
name: "my_project"
data_dir: "data"
mock_instruments: true
```

`data_dir: data` keeps this project's runs in `my_project/data/`. `mock_instruments: true` is the project default for mock mode ([Step 2](02-mock-instruments.md)).

`tests/test_example.py`:

```python
@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "nominal": 3.3, "unit": "V"})
def test_rail_within_spec(dmm, verify) -> None:
    """``verify`` looks up the ``v_rail`` limit by name."""
    verify("v_rail", float(dmm.measure_dc_voltage()))
```

- `dmm` comes from `tests/conftest.py`: a `MagicMock` whose `measure_dc_voltage()` returns `3.3`.
- `verify` is a fixture from the TesterKit pytest plugin. It records the measurement, looks up the `v_rail` limit, and fails the test if the value is outside it.
- `@pytest.mark.testerkit_limits` attaches the limit to the test. [Step 4](04-limits.md) covers limits.

## View the run

```bash
testerkit runs
```

```text
Run ID         Started                    UUT Serial      Project              Station              Outcome    Phase
-------------------------------------------------------------------------------------------------------------------------------
77770c7d-59e1  2026-11-26T22:54:32-0700                   my_project                                passed     development
```

```bash
testerkit show 77770c7d-59e1
```

```text
Test Run: 77770c7d-59e1-44b3-a8e5-035b9b7bddc0
  UUT Serial:
  Station:
  Outcome: passed
  Started: 2026-11-26T22:54:32-0700
  Ended:   2026-11-26T22:54:32-0700
  Steps: 1
  Measurements: 1 (0 failed)

Step Results:
   0. test_rail_within_spec: passed (1 measurements)

Measurements:
  v_rail: 3.3 V [passed]  limit 3.2 to 3.4
```

Run IDs and timestamps differ on your machine. The operator UI shows the same run:

```bash
testerkit serve    # http://localhost:8000
```

Each run is one Parquet file (columnar, readable with DuckDB or pandas) under `data/runs/runs/<date>/`, where `<date>` is the UTC date, named `<timestamp>_<run id prefix>_<serial>.parquet`. [Query API](../reference/data/query-api.md) covers reading runs from Python.

`init` also ran `git init` in `my_project/` (pass `--no-git` to skip it).

## Next

- [Step 1: First Test](01-first-test.md) walks through these files line by line.
- Swap the mock for a driver: [Step 2](02-mock-instruments.md). TesterKit does not ship instrument drivers; bring PyVISA, PyMeasure or a vendor library.
- Add a station, part and fixture: `testerkit init <name> --tier bench`, covered from [Step 6](06-specifications.md) on. See [Tiers](../concepts/overview/tiers.md) for what each `--tier` adds.
- AI assistance is optional: `testerkit setup claude-code`, `testerkit setup claude-desktop` or `testerkit setup copilot` ([MCP integration](../how-to/overview/mcp-integration.md)).
- [Writing Tests](../how-to/execution/writing-tests.md) and the [Configuration Reference](../reference/configuration.md).

> **Try it without installing.** [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/pragmatest-dev/testerkit-starter) opens a browser sandbox with mock-instrument tests, the operator UI, analytics and AI integration. Real instrument control needs a local install.
