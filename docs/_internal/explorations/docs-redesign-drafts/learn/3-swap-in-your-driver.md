# 3. Swap in your driver

So far `dmm` returns 3.3 V whatever we do, even with the supply turned off. In this step we replace the fixed values with driver classes, the way you will on your own bench.

TesterKit doesn't come with instrument drivers. You bring your own: PyVISA, PyMeasure, the vendor's library or a class you wrote. Any Python class works. [Instrument drivers](../set-up-the-bench/instrument-drivers.md) shows how to choose.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Write the drivers

These two talk to a simulated board, so you can follow along without hardware. A real driver has the same methods and sends commands to the instrument instead.

```python
# drivers/bench.py
"""Drivers for the tutorial's bench. The board they connect to is simulated."""
import os


class Board:
    """Stands in for a 5 V to 3.3 V board on the bench."""

    output = float(os.environ.get("BOARD_OUTPUT", "3.31"))
    vin = 0.0
    powered = False

    @classmethod
    def rail(cls) -> float:
        # the regulator needs about 1.1 V of headroom
        return round(min(cls.output, max(cls.vin - 1.1, 0.0)), 3) if cls.powered else 0.0


class PSU:
    manufacturer, model, serial = "Tutorial", "PSU-1", "PSU001"

    def __init__(self, resource: str) -> None:
        self.resource = resource

    def set_voltage(self, volts: float) -> None:
        Board.vin = volts

    def enable_output(self) -> None:
        Board.powered = True

    def disable_output(self) -> None:
        Board.powered = False

    def measure_current(self) -> float:
        return 0.12 if Board.powered else 0.0


class DMM:
    manufacturer, model, serial = "Tutorial", "DMM-1", "DMM001"

    def __init__(self, resource: str) -> None:
        self.resource = resource

    def measure_dc_voltage(self) -> float:
        return Board.rail()
```

`manufacturer`, `model` and `serial` tell TesterKit exactly which instrument made a reading. Give your own drivers these three as well, because we'll need them in steps 7 and 8.

One thing to remember for the next step: below about 4.4 V in, the output can't stay at 3.31 V. It follows the input down, 1.1 V below it. At 4.0 V in you get 2.9 V out.

## Use them in the tests

A test asks for `psu` and `dmm` by name, and `tests/conftest.py` decides what it gets. Replace the whole file:

```python
# tests/conftest.py
import pytest

from drivers.bench import DMM, PSU


@pytest.fixture
def psu():
    supply = PSU("TCPIP::192.168.1.101::INSTR")
    yield supply
    supply.disable_output()


@pytest.fixture
def dmm():
    return DMM("TCPIP::192.168.1.100::INSTR")
```

[`yield`](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended) splits the fixture in two:

1. Everything before it runs first. Here, that makes the supply.
2. `yield` hands the supply to the test, and the test runs.
3. Everything after it runs when the test is over, whether it passed, failed or broke.

That makes the last part the place to turn things off.

`conftest.py` imports from `drivers/`, and pytest doesn't look in the project folder by default. `testerkit init` has already told it to, with this [setting](https://docs.pytest.org/en/stable/reference/reference.html#confval-pythonpath) in `pyproject.toml`. If you ever see `No module named 'drivers'`, check that it's still there:

```toml
pythonpath = ["."]
```

One setting does need to change. The project was created with [mock instruments](../build-tests/mock-instruments.md) turned on: they take the place of real ones and return the fixed values we used so far. We have drivers now, so take that line out of `testerkit.yaml`. This is all that's left:

```yaml
# testerkit.yaml
name: "power_board"
data_dir: "data"
```

## Run it

```bash
pytest -v --uut-serial PB-0001
```

```text
tests/test_power_board.py::test_output_voltage PASSED                    [ 50%]
tests/test_power_board.py::test_input_current PASSED                     [100%]
2 passed in 0.14s
```

The tests didn't change at all. That's the point of asking for `dmm` by name: the same test runs on fixed values, a simulator or the real meter.

> **Each test sets up what it needs.** `test_input_current` turns the supply on itself, although the test before it already did. The supply goes off after every test, so without that line it would read 0 A and record it without complaint, because `measure` doesn't judge.

## Next

The board now reacts to its input. Next we'll [sweep the input voltage](4-sweep-the-input.md).
