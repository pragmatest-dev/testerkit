# Existing pytest project

At the end your existing tests still run as before, each `pytest` run is saved, and one test saves its reading. You need Python 3.11 or later and a suite that runs with `pytest`. If pytest is new to you, start with [A plain pytest test](tutorial/plain-test.md).

The example is a file with three tests:

```python
# test_converter.py
def read_output_voltage():
    """Stands in for your own code that reads the meter."""
    return 3.31


def test_output_voltage():
    assert 3.2 <= read_output_voltage() <= 3.4


def test_startup_message():
    assert "READY" in "PB-100 READY"


def test_serial_format():
    assert "PB-0001".startswith("PB-")
```

## Installation

Install TesterKit in the environment that runs your tests:

```bash
pip install testerkit
```

It needs pytest 8.0 or later, and `pip` updates an older one. pytest loads TesterKit by itself, so your files don't change.

Then add one file, in the folder where you start `pytest`:

```yaml
# testerkit.yaml
name: converter-tests
data_dir: data
```

`name` is saved with each run. `data_dir` puts the results in `data/` in the project, so add `data/` to your `.gitignore`. Without this file, the results go to [a folder in your user account](../data/data-directory.md).

## Unchanged behavior

Run `pytest -v`. The tests and their outcomes are the same:

```text
test_converter.py::test_output_voltage PASSED                            [ 33%]
test_converter.py::test_startup_message PASSED                           [ 66%]
test_converter.py::test_serial_format PASSED                             [100%]
```

What is new:

- **Some lines in the output.** One of them is `Running without a sequence.` A [sequence](../sequences/sequences.md), a file that lists what to run, is optional, and the run counts like any other.
- **A saved [run](../runs/runs.md).** `testerkit runs` lists it, and `testerkit show` with its ID prints the outcome of each test.

Your own pytest fixtures, the functions in `conftest.py` that prepare something for a test, still work. If one has the same name as one of TesterKit's, such as `verify`, yours is used. **Rename a fixture of yours that is called `context`, `part`, `station_config`, `fixture_config`, `instrument_records` or `mock_instruments`.** TesterKit uses these itself, and every test can stop with an error, also those that don't use it. [pytest fixtures](../reference/pytest-fixtures.md) lists TesterKit's names.

## First saved measurement

An `assert` saves no reading. Change one test to use `verify`, a pytest fixture from TesterKit:

```python
# test_converter.py (excerpt)
def test_output_voltage(verify):
    verify("v_out", read_output_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

It fails outside the limit, as the `assert` did. `testerkit show` now has the reading:

```text
Measurements:
  v_out: 3.31 V [passed]  limit 3.2 to 3.4
```

Change the other tests when you need their readings, or leave them. The last two here have nothing to measure. [Measurements](../tests/measurements.md) explains what is saved.

## Opt-outs

To run once without TesterKit, [turn the plugin off](https://docs.pytest.org/en/stable/how-to/plugins.html#deactivating-unregistering-a-plugin-by-name):

```bash
pytest -p no:testerkit
```

No run is saved. A test that uses `verify` then stops with `fixture 'verify' not found`.

To keep it off for a whole suite, add the option to the pytest settings you already have. Only if you have none, create this file, because pytest then ignores the settings in `pyproject.toml`:

```ini
# pytest.ini
[pytest]
addopts = -p no:testerkit
```

## Related pages

- [Tutorial](tutorial/index.md): what else you can add, one thing at a time.
- [Write a test](../tests/write-a-test.md): a test that leaves the bench safe.
- [Projects](../configuration/projects.md): the other settings in `testerkit.yaml`.
