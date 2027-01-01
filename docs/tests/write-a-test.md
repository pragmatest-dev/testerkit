# Write a test

At the end of this page, a test applies 5 V to a board, judges its 3.3 V rail and switches the supply off, also when the test fails. You need TesterKit [installed](../get-started/quickstart.md), and the idea of a [test and its arguments](tests.md).

Work in a copy of the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify). Its instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values, so nothing on your bench is switched on.

## Test file

In the project folder, create the file with `test new`. It asks which instruments the test uses. Answer with their names, separated by commas:

```bash
testerkit test new output_voltage
```

```text
Instruments to use in test, or Enter to skip: psu, dmm
Created tests/test_output_voltage.py

Next: pytest tests/test_output_voltage.py
```

The path is shortened here. The new file holds one test, with the instruments and TesterKit's `context` and `verify` as arguments. You replace its placeholder content below. An existing file is never overwritten.

## Instruments

`psu`, the power supply, and `dmm`, the multimeter, are [fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are), functions that prepare something for a test. In this example they are in `conftest.py`, pytest's file for shared definitions.

They can also come from a [station file](../stations/stations.md), the description of your bench. Then `test new` lists their names in its question. Define each name in one of the two places. With both, the run stops before the first test.

## Measurement

Replace the content of the new file:

```python
# tests/test_output_voltage.py
"""Tests for output_voltage."""

V_OUT = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_output_voltage(powered_psu, dmm, verify) -> None:
    """Check the 3.3 V rail with 5 V at the input."""
    verify("output_voltage", dmm.measure_dc_voltage(), limit=V_OUT)
```

`verify` saves the reading and fails the test if it is outside `V_OUT`. [Measurements](measurements.md) explains what is saved. `powered_psu` is a fixture you add next.

## Safe exit

A `psu.disable_output()` as the last line of the test isn't enough: a failed `verify` stops the test at its own line, and the supply stays on. Put the switching in a fixture instead:

```python
# conftest.py (additions)
import time  # at the top, beside "import pytest"


@pytest.fixture
def powered_psu(psu):
    """Apply 5 V for one test, then switch the supply off."""
    try:
        psu.set_voltage(5.0)
        psu.set_current_limit(0.5)
        psu.enable_output()
        time.sleep(0.5)  # until your rail has settled
        yield psu
    finally:
        psu.disable_output()
```

The test runs at [`yield`](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended). The code under `finally` runs after it:

- **After a pass, a failure or an error** in the test.
- **After an error while switching on,** such as in `enable_output`.
- **After Ctrl-C, or a [time limit](../sequences/timeouts.md) in a sequence.** The test is interrupted once, then the cleanup runs to its end. Pressing Ctrl-C again doesn't cut it short, because that could leave an output on.

**On Linux and macOS, Ctrl-\\ skips the rest of the cleanup.** It ends the run at once, and the supply can stay on.

If `disable_output` itself breaks, the test is recorded as errored. Check the supply by hand then.

Keep the cleanup in a fixture, not in the test. On Python 3.13, an interruption can skip a `finally` in a function that also has a `while` loop. TesterKit prints a warning about it at the start of each run; `powered_psu` has no loop, so its cleanup still runs.

## Run

```bash
pytest -v tests/test_output_voltage.py
```

```text
tests/test_output_voltage.py::test_output_voltage PASSED                 [100%]
```

`testerkit runs` lists the run with its ID. `testerkit show` with that ID prints, in part:

```text
Measurements:
  output_voltage: 3.31 V [passed]  limit 3.2 to 3.4
```

The run uses mocks because the example has `mock_instruments: true` in `testerkit.yaml` and `--mock-instruments` in `pytest.ini`. **In a project with neither, plain `pytest` uses the real instruments.**

Before you use real instruments, put your own [drivers](../stations/bring-a-driver.md) and addresses in place of the example's. Check that 5 V and 0.5 A suit your board, and that the rail settles within the wait. Then add `--no-mock-instruments` to the `pytest` command.

## Related pages

- [Record a value](record-a-value.md): choose between `verify`, `measure`, `observe` and `stream`.
- [Setup and cleanup](../sequences/setup-and-cleanup.md): steps that run around a whole sequence.
- [Debug a test](debug-a-test.md): find out why a test goes wrong.
