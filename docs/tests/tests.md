# Tests

In TesterKit, a test is a pytest test: a Python function that [pytest](https://docs.pytest.org/en/stable/), a testing library, finds and runs. This one, from the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), applies 5 V to a board and checks its 3.3 V supply rail:

```python
# tests/test_rail.py (excerpt)
V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail_within_spec(verify, psu, dmm) -> None:
    """Source 5 V into the rail input and log the output voltage."""
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

`psu` is the power supply and `dmm` the multimeter. The example defines them in [`conftest.py`](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files), pytest's file for shared definitions. They are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. The example never switches the supply off. [Write a test](write-a-test.md) shows how a test leaves a real bench safe.

`verify` is from TesterKit. It saves the reading as `v_rail` and compares it with the limit, `V_RAIL`. If this reading were outside, `verify` would still save it, then fail the test at that line.

pytest alone reports that the test passed. TesterKit also saves the reading, 3.31 V, and its limit. TesterKit builds on pytest because it is the [most used testing library in Python](https://lp.jetbrains.com/python-developers-survey-2024/), so AI assistants know it well, and because it is designed to be extended.

A pytest test that uses nothing from TesterKit runs too, and its result is saved.

## Test function

By default, pytest looks for functions whose names start with `test`, in files named `test_*.py` or `*_test.py` ([the full rules](https://docs.pytest.org/en/stable/explanation/goodpractices.html#conventions-for-python-test-discovery)).

## Arguments

A test names what it needs in the brackets, and pytest passes it in. These arguments are [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are), functions that prepare something for a test. A fixture can come from:

- **Your project**, like `psu` and `dmm` here.
- **Your station file.** A [station](../stations/stations.md) is a test bench, described in YAML, a text format for settings. TesterKit makes a fixture for each [instrument](../stations/instruments.md) in the file, with its name there, such as `dmm`.
- **TesterKit**, like `verify`.

An argument can also be a value, such as an input voltage from a [sweep](sweeps.md), which runs the test with each value in a list.

## Provided fixtures

TesterKit's fixtures include:

- `verify` saves a number as a [measurement](measurements.md) and judges it against a limit.
- `measure` saves a number as a measurement without judging it.
- `observe` saves any kind of value, such as a firmware version or a photo, without a limit and not as a measurement.
- `stream` adds a sample to a signal recorded over time.
- `context` gives the test facts about the unit, the board or other product being tested, such as its serial number.
- `prompt` asks a question of the operator, the person at the bench.

[Record a value](record-a-value.md) helps you choose.

## Recorded data

TesterKit saves a record of each test it runs, called a step. TesterKit's `show` command prints this, among other lines, for a [run](../runs/runs.md), the results of testing one unit once:

```text
Step Results:
   0. test_rail_within_spec: passed (1 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

The record also has the test's file, its start and end time, and the message of an error that ended it. The 5 V setting is missing, because the test doesn't record it. [Inputs and outputs](inputs-and-outputs.md) shows how to record it.

## Test outcome

A test ends with one of these outcomes, among others:

- **passed**: it judged something, and nothing it judged failed.
- **failed**: in the test, a reading was outside its limit, an `assert` was false, or `pytest.fail()` was called.
- **errored**: another error stopped the test or one of its fixtures, such as an instrument that didn't reply.
- **done**: it ran to its end and judged nothing, for example because it only uses `measure`.

A test written as a [`unittest.TestCase`](https://docs.python.org/3/library/unittest.html) method is saved as `failed` when a `self.assertEqual` doesn't hold. When it holds, the test is `done`, unless something else in the test judged.

pytest itself shows a done test as `PASSED`, and an errored one as `FAILED`, or as `ERROR` when a fixture broke.

[`assert`](https://docs.pytest.org/en/stable/how-to/assert.html#asserting-with-the-assert-statement) is Python's own check. An `assert` in the test, or in a [helper file of the tests folder](../runs/outcomes.md), counts as judging. The [`01-vanilla` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/01-vanilla) has the same test without `verify`:

```python
# tests/test_rail.py (excerpt)
def test_rail_within_spec(psu, dmm) -> None:
    """Source 5 V into the rail input and check the output is in spec."""
    psu.set_voltage(5.0)
    psu.enable_output()
    v = dmm.measure_dc_voltage()
    assert 3.2 <= v <= 3.4
```

The same command shows no measurement for it:

```text
  Measurements: 0 (0 failed)

Step Results:
   0. test_rail_within_spec: passed
```

## Tests and steps

A [sequence](../sequences/sequences.md) is a YAML file that lists what to run, in order. Each entry is a [step](../sequences/steps.md), which can name a test and hold its settings, such as limits. Several sequences can use the same test. Without a sequence, a test's step has the name of its test function, as in the output above. Tests with one name in different files are [different steps](../data/step-records.md#step-record).

## Related pages

- [Write a test](write-a-test.md): the whole task, with a safe end.
- [Measurements](measurements.md): what `verify` saves.
- [Outcomes](../runs/outcomes.md): every outcome, including skipped.
- [pytest fixtures](../reference/pytest-fixtures.md): the full list.
