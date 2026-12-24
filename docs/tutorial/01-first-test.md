# Step 1: Run Something

**Goal:** Install TesterKit and run your first test against a mock instrument.

```bash
pip install testerkit
testerkit init my_project --tier bringup
cd my_project
pytest -v
```

```text
tests/test_example.py::test_rail_within_spec PASSED                      [100%]

============================== 1 passed in 0.06s ===============================
```

You now have a project with one mock instrument and one passing measurement, with no station or part YAML. This is the **bringup** tier: the smallest scaffold that records a real measurement. See [Tiers](../concepts/overview/tiers.md) for what the other tiers add.

`pip install testerkit` provides the `testerkit` CLI and the pytest plugin. Your tests are ordinary pytest functions; the plugin adds the hardware-test fixtures and markers.

## What `init --tier bringup` created

```text
my_project/
├── testerkit.yaml
├── pyproject.toml
├── tests/
│   ├── conftest.py
│   └── test_example.py
└── reports/
```

It also writes `README.md`, `.gitignore` and `.vscode/`. `data/` appears after the first `pytest` run.

### `testerkit.yaml`

```yaml
# testerkit.yaml
name: "my_project"
data_dir: "data"
mock_instruments: true
```

`data_dir: data` stores this project's runs in `my_project/data/`. `mock_instruments: true` is the project default for [mock mode](02-mock-instruments.md).

### `tests/conftest.py`

```python
@pytest.fixture
def dmm() -> MagicMock:
    """Bench DMM. Replace MagicMock with a real driver."""
    inst = MagicMock()
    inst.measure_dc_voltage.return_value = 3.3
    return inst
```

`conftest.py` also defines a `psu` fixture the same way. `MagicMock` stands in for a real driver. [Step 2](02-mock-instruments.md) replaces it with TesterKit's `Mock` helper wrapped around a driver class.

### `tests/test_example.py`

```python
@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "nominal": 3.3, "unit": "V"})
def test_rail_within_spec(dmm, verify) -> None:
    """``verify`` looks up the ``v_rail`` limit by name."""
    verify("v_rail", float(dmm.measure_dc_voltage()))
```

- `verify` is a fixture from the TesterKit plugin. It records the measurement, checks it against the limit and fails the test if the value is out of band. [Step 3](03-fixtures.md) covers it.
- `@pytest.mark.testerkit_limits(v_rail={...})` gives the test a limit named `v_rail`. `verify("v_rail", ...)` finds it by that name. [Step 4](04-limits.md) covers limits.

## See the run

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
Step Results:
   0. test_rail_within_spec: passed (1 measurements)

Measurements:
  v_rail: 3.3 V [passed]  limit 3.2 to 3.4
```

Run IDs and timestamps differ on your machine. The serial column is empty until you give one with `--uut-serial`.

## Troubleshooting

**"pytest: command not found"** — `testerkit` is not installed in the active environment. Activate your virtualenv and run `pip install testerkit`.

**"No tests collected"** — the file name must start with `test_` and each function with `test_`.

**"fixture 'dmm' not found"** — the fixture lives in `tests/conftest.py`. Run `pytest` from the project directory, or keep `conftest.py` in the folder of the tests that use it.

## What you learned

- `testerkit init <name> --tier bringup` writes `testerkit.yaml`, `tests/conftest.py` and `tests/test_example.py`.
- `pytest` runs one test against a mock `dmm`, checks `v_rail` against an inline limit and records the measurement under `data/`.
- `testerkit runs` and `testerkit show <run_id>` read it back.

← [Quick Start](quickstart.md)  |  [Step 2: Mock Instruments →](02-mock-instruments.md)
