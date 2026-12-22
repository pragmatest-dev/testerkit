# 3. Swap in your driver

So far `dmm` returns 3.3 V whatever we do, even with the supply turned off. In this step we replace the fixed values with driver classes, the way you will on your own bench.

TesterKit doesn't come with instrument drivers. You bring your own: PyVISA, PyMeasure, the vendor's library or a class you wrote. Any Python class works.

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

The line after `yield` runs when the test is over, even if it failed. That's the place to turn things off.

Two settings need to change. Tell pytest where to find `drivers/`, by adding this line to `pyproject.toml` under `[tool.pytest.ini_options]`:

```toml
pythonpath = ["."]
```

The project was created with mock instruments turned on. We have drivers now, so take that line out of `testerkit.yaml`. This is all that's left:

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
2 passed in 0.04s
```

The tests didn't change at all. That's the point of asking for `dmm` by name: the same test runs on fixed values, a simulator or the real meter.

> **Each test sets up what it needs.** `test_input_current` turns the supply on itself, although the test before it already did. Without that, it would read 0 A and record it without complaint, because `measure` doesn't judge.

## Next

The board now reacts to its input. Next we'll [sweep the input voltage](4-sweep-the-input.md).
