# Step 2: Running Without Hardware

**Goal:** Replace the scaffold's `MagicMock` with a driver class wrapped by TesterKit's `Mock`, so the same fixture runs mocked on a laptop and real on the bench.

Step 1's `conftest.py` returns a `MagicMock` for `dmm` every time. The test never sees a driver class, so there is nothing to swap for hardware. Add a driver class in a `drivers/` folder at the project root and let `conftest.py` choose.

## Add a driver class

Create `drivers/__init__.py` and `drivers/dmm.py` next to `tests/`:

```python
# drivers/__init__.py
from drivers.dmm import DMM

__all__ = ["DMM"]
```

```python
# drivers/dmm.py
class DMM:
    """Placeholder driver. Replace with PyVISA / PyMeasure / a vendor library."""

    def __init__(self, resource: str) -> None:
        self.resource = resource

    def measure_dc_voltage(self) -> float:
        raise NotImplementedError("talk to the real instrument here")
```

TesterKit does not ship instrument drivers. Use [PyMeasure](https://pymeasure.readthedocs.io/), [PyVISA](https://pyvisa.readthedocs.io/), a vendor library, or your own class. `Mock` works with any of them.

## Let `conftest.py` choose

`tests/` is the only folder pytest puts on the import path, so tell pytest to add the project root too. In `pyproject.toml`, add one line under `[tool.pytest.ini_options]`:

```toml
pythonpath = ["."]
```

Then edit the scaffold's `tests/conftest.py`: add the imports, and replace only the `dmm` fixture. Keep the `psu` fixture; [step 3](03-fixtures.md) uses it.

```python
# tests/conftest.py
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from drivers import DMM

from testerkit import Mock


@pytest.fixture
def dmm(mock_instruments) -> DMM:
    if mock_instruments:
        return Mock(DMM, measure_dc_voltage=3.31)
    return DMM(resource="TCPIP::192.168.1.102::INSTR")


@pytest.fixture
def psu() -> MagicMock:
    """Bench PSU. Replace MagicMock with a real driver."""
    inst = MagicMock()
    inst.measure_voltage.return_value = 5.0
    inst.measure_current.return_value = 0.1
    return inst
```

`mock_instruments` is a fixture from the TesterKit plugin. It is `True` when mock mode is on. `Mock(DMM, measure_dc_voltage=3.31)` returns a stand-in `DMM` whose `measure_dc_voltage()` returns `3.31`. The test from step 1 is unchanged.

## Run it

The scaffold's `testerkit.yaml` has `mock_instruments: true`, so plain `pytest` runs mocked:

```text
$ pytest -v
tests/test_example.py::test_rail_within_spec PASSED                      [100%]

============================== 1 passed in 0.06s ===============================
```

Turn mock mode off and the fixture builds the real driver. This placeholder driver has no instrument behind it:

```text
$ pytest -v --no-mock-instruments
tests/test_example.py::test_rail_within_spec FAILED                      [100%]
...
E       NotImplementedError: talk to the real instrument here
drivers/dmm.py:8: NotImplementedError
```

Mock mode resolves in this order, highest first:

1. `--mock-instruments` or `--no-mock-instruments` on the command line.
2. `TESTERKIT_MOCK_INSTRUMENTS=1` in the environment.
3. `mock_instruments:` in the selected [profile](../how-to/execution/profiles.md), if there is one.
4. `mock_instruments:` in `testerkit.yaml`.
5. Off.

A command-line flag beats the environment variable. `TESTERKIT_MOCK_INSTRUMENTS=1 pytest --no-mock-instruments` runs against real hardware.

## What `Mock` returns

```python
# Constant return
dmm = Mock(DMM, measure_dc_voltage=3.31)

# Map by argument — different return per query string
dmm = Mock(DMM, query={"MEAS:VOLT:DC?": "3.300", "*IDN?": "Keysight,34461A,..."})

# Callable — for noise or sweeps
import random
dmm = Mock(DMM, measure_dc_voltage=lambda: 3.3 + random.gauss(0, 0.005))
```

A method you do not configure does nothing and returns `None`. Reading an attribute you never configured raises `AttributeError`, so a missing mock value fails loudly.

## What you learned

- `mock_instruments` is on from `testerkit.yaml`, the environment, or a command-line flag.
- `Mock(DriverClass, method=return_value, ...)` wraps any driver class.
- The `conftest.py` fixture decides real or mock. The test body does not change.

Later steps move this choice out of `conftest.py` into a station file ([Step 7](07-real-instruments.md)), so one setting covers every test on a bench. [Mock mode](../how-to/configuration/mock-mode.md) covers it in full.

← [Step 1: Run Something](01-first-test.md)  |  [Step 3: pytest-native tests →](03-fixtures.md)
