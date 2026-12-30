# Vary a limit

You give the output ripple of a board one limit up to 50 °C and another up to 85 °C, first in a sequence, then in the part file, and check that no tested temperature is without a limit. You need a [sequence](../sequences/write-a-sequence.md) and to know what [bands](bands.md) are.

## Sequence bands

The test gets the temperature as an argument:

```python
# tests/test_ripple.py
def test_ripple(verify, chamber, powered_board, scope, temperature: float) -> None:
    """Check the output ripple at one temperature."""
    chamber.go_to(temperature)
    verify("ripple", scope.measure_ripple())
```

`verify` is from TesterKit. The other arguments are [pytest fixtures](../tests/tests.md#arguments): functions that prepare something for a test. They are unrelated to a fixture file, which describes wiring. They are in `conftest.py`, pytest's file for shared definitions:

```python
# conftest.py
import time
from collections.abc import Iterator

import pytest


class SimulatedChamber:
    """Stands in for a temperature chamber."""

    temperature = 25.0

    def go_to(self, celsius: float) -> None:
        """Return when the board is at the temperature."""
        self.temperature = celsius


class SimulatedSupply:
    """Stands in for the power supply of the board."""

    def set_current_limit(self, amps: float) -> None: ...

    def set_voltage(self, volts: float) -> None: ...

    def enable_output(self) -> None: ...

    def disable_output(self) -> None: ...


class SimulatedScope:
    """Stands in for an oscilloscope. The ripple is higher on a hot board."""

    def __init__(self, chamber: SimulatedChamber) -> None:
        self.chamber = chamber

    def measure_ripple(self) -> float:
        """Return the ripple in volts, peak to peak."""
        return 0.062 if self.chamber.temperature > 50 else 0.031


@pytest.fixture(scope="session")
def chamber() -> Iterator[SimulatedChamber]:
    """Provide the chamber, and bring it back to 25 degrees at the end."""
    device = SimulatedChamber()
    try:
        yield device
    finally:
        device.go_to(25)


@pytest.fixture
def scope(chamber: SimulatedChamber) -> SimulatedScope:
    """Provide the oscilloscope."""
    return SimulatedScope(chamber)


@pytest.fixture
def powered_board() -> Iterator[None]:
    """Power the board for one test, then switch the supply off."""
    psu = SimulatedSupply()
    psu.set_current_limit(0.5)
    psu.set_voltage(5.0)
    try:
        psu.enable_output()
        time.sleep(0.1)  # time for the rail to settle
        yield
    finally:
        psu.disable_output()
```

The classes stand in for the instruments: nothing here controls real hardware. On a bench, return your own drivers from the fixtures and keep the current limit, the settling time and the `finally` that switches the supply off. `go_to` has to wait until the board is at the temperature.

**The board is powered while the chamber changes temperature.** If yours must not be, switch the supply on after `go_to`, with the same wait and `finally`.

State the bands on the step:

```yaml
# sequences/ripple.yaml
steps:
  - name: ripple_over_temperature
    test: tests/test_ripple.py::test_ripple
    sweeps:
      - {temperature: [25, 85]}
    limits:
      ripple:
        unit: Vpp
        bands:
          - when: {temperature: {high: 50}}
            high: 0.05
          - when: {temperature: {low: 50, high: 85, comparator: GTLE}}
            high: 0.08
```

Each band is a complete limit, so state in each one everything that it judges by. Only `unit`, written beside `bands`, holds for all of them.

Run `pytest --sequence ripple`, copy the run's id from `testerkit runs`, and print the run with `testerkit show <run_id>`. Each reading has its own limit:

```text
Measurements:
  ripple: 0.031 Vpp [passed]  limit <= 0.05  at temperature=25
  ripple: 0.062 Vpp [passed]  limit <= 0.08  at temperature=85
```

## Part bands

If the values are in your product's specification, state them once in the [part](../parts/parts.md), as a [characteristic](../parts/characteristics.md):

```yaml
# parts/demo_buck.yaml
part_number: DEMO-BUCK-3V3
name: Demo 3.3 V buck converter
pins:
  TP_VOUT: {designator: TP2, net: VOUT_3V3, type: signal}
characteristics:
  ripple:
    function: ac_voltage
    direction: output
    unit: Vpp
    pin: TP_VOUT
    bands:
      - when: {temperature: {high: 50}}
        high: 0.05
      - when: {temperature: {low: 50, high: 85, comparator: GTLE}}
        high: 0.08
```

The datasheet gives a maximum here, so each band states `high`. `LE`, at most, says in the step which end is checked.

```yaml
# sequences/ripple.yaml
steps:
  - name: ripple_over_temperature
    test: tests/test_ripple.py::test_ripple
    sweeps:
      - {temperature: [25, 85]}
    limits:
      ripple: {characteristic: ripple, comparator: LE}
```

The run prints the same limits as before. TesterKit uses the project's only part without being told.

## Coverage check

A sequence is compared with its bands before a run. In the first `sequences/ripple.yaml`, the one with bands, add the temperatures at the edges to the sweep, and one that you expect to be refused:

```yaml
# sequences/ripple.yaml (under steps[]:)
sweeps:
  - {temperature: [25, 50, 51, 85, 105]}
```

```bash
testerkit validate sequences/ripple.yaml
```

```text
sequences/ripple.yaml failed
sequences/ripple.yaml: steps.ripple_over_temperature.limits.ripple.bands: no band of limit `ripple` holds the planned vector temperature=105; the bands apply when: {temperature: {high: 50}}, {temperature: {low: 50, high: 85, comparator: GTLE}}
  Fix: add a band whose `when:` covers it, or give the limit its own low/high
```

The path is shortened here. Remove 105, and the file is `passed`.

- **Only the values in the sweep are checked.** A gap between two bands is found when the sweep has a value in it.
- **Gaps in a part's bands are found too.** A run with such a gap stops before the first test.

The policy [`require_band_coverage`](../profiles/policies.md#instrument-coverage) is another check: it compares the accuracy bands of your instruments with the part, not the bands of a limit.

## Related pages

- [Condition names](condition-names.md): what else can supply a condition.
- [Spec limits](spec-limits.md): limits from the part.
