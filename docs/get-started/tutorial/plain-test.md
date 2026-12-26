# 1. A plain pytest test

You write a test for a power board that makes 3.3 V from 5 V, using only pytest. You need the project from the [Quickstart](../quickstart.md), with its environment activated.

## Starting point

The project `first_board` has an example test that already uses TesterKit. Delete `tests/test_example.py`. You replace `tests/conftest.py` below, and write a new test.

Nothing in lessons 1 to 7 touches hardware. The instruments are [mocks](../../stations/mocks.md). A mock is an object that takes the place of a driver, the code that talks to an instrument. It returns the values you gave it. These are made with [`MagicMock`](https://docs.python.org/3/library/unittest.mock.html#unittest.mock.MagicMock) from Python's standard library, which accepts any call.

## The test

```python
# tests/test_board.py
import time

import pytest


def test_input_current(supply):
    supply.set_voltage(5.0)
    supply.enable_output()
    time.sleep(0.5)  # until the board has settled
    assert supply.measure_current() <= 0.1


@pytest.mark.parametrize("vin", [4.5, 5.0, 5.5])
def test_rail(supply, dmm, vin):
    supply.set_voltage(vin)
    supply.enable_output()
    time.sleep(0.5)  # until the rail has settled
    assert 3.2 <= dmm.measure_dc_voltage() <= 3.4
```

A **test function** is a function whose name starts with `test`, in a file whose name starts with `test_`. pytest [finds and runs it](https://docs.pytest.org/en/stable/explanation/goodpractices.html#conventions-for-python-test-discovery). [`assert`](https://docs.pytest.org/en/stable/how-to/assert.html#asserting-with-the-assert-statement) fails the test if what follows is false.

`@pytest.mark.parametrize` is a [**marker**](https://docs.pytest.org/en/stable/how-to/mark.html), a label above a test. [This one](https://docs.pytest.org/en/stable/how-to/parametrize.html#pytest-mark-parametrize-parametrizing-test-functions) runs `test_rail` once for each value of `vin`, the input voltage.

## The fixtures

`supply` and `dmm` are **pytest fixtures**, [functions that prepare something for a test](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are). pytest calls the fixture with the name of the argument and passes its result to the test. Fixtures for several test files go in [`conftest.py`](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files):

```python
# tests/conftest.py
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def psu():
    """The power supply, simulated."""
    simulated = MagicMock()
    simulated.measure_current.return_value = 0.05
    return simulated


@pytest.fixture
def dmm():
    """The multimeter, simulated."""
    simulated = MagicMock()
    simulated.measure_dc_voltage.return_value = 3.31
    return simulated


@pytest.fixture
def supply(psu):
    """The power supply with a current limit, switched off after the test."""
    psu.set_current_limit(0.5)
    yield psu
    psu.disable_output()
```

- `psu` is the power supply. It always measures 0.05 A.
- `dmm` is the multimeter. It always reads 3.31 V.
- `supply` takes `psu` and limits its current to 0.5 A. The test runs at [`yield`](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended). Afterwards `supply` switches the output off, also when the test failed.

**"Fixture" has a second meaning on the bench:** the hardware that holds and connects the board. In these docs, a [fixture file](../../fixtures/fixtures.md) describes that one, and "pytest fixture" is the function.

## The run

In the project folder:

```bash
pytest -v
```

Only the lines for the tests are shown, here and in the next lessons:

```text
tests/test_board.py::test_input_current PASSED                           [ 25%]
tests/test_board.py::test_rail[4.5] PASSED                               [ 50%]
tests/test_board.py::test_rail[5.0] PASSED                               [ 75%]
tests/test_board.py::test_rail[5.5] PASSED                               [100%]
```

The value in brackets is `vin`. To run only some tests, [select them](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run) by a part of their name:

```bash
pytest -v -k input_current
```

```text
tests/test_board.py::test_input_current PASSED                           [100%]
```

## Missing piece

All four passed, but at what voltage? `testerkit runs` lists the run, and `testerkit show` with its ID prints, in part:

```text
  Measurements: 0 (0 failed)

Step Results:
   0. test_input_current: passed
   1. test_rail: passed
```

TesterKit saved that the tests ran. It has no readings, because `assert` doesn't pass them on. The three voltages of `test_rail` count as one step. The [next lesson](saved-measurements.md) saves them.

## Related pages

- [Tests](../../tests/tests.md): what TesterKit adds to a pytest test.
- [Mocks](../../stations/mocks.md): TesterKit's own way to make them.
- [`01-vanilla`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/01-vanilla): a similar project to download.
