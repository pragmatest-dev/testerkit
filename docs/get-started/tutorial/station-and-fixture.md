# 6. The station and the fixture

You move the instruments and the wiring from Python to two files. You need the project from [lesson 5](part.md). The instruments are still mocks.

## Starting point

`psu` and `dmm` are functions in `conftest.py`. For a second bench you would have to edit them, and the results don't say which bench or instrument was used.

## Station file

A [station](../../stations/stations.md) is a test bench. Create the folder `stations` and this file:

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  psu:
    type: psu
    mock: true
    mock_config:
      measure_current: 0.05
  dmm:
    type: dmm
    mock: true
    mock_config:
      measure_dc_voltage: 3.31
```

`psu` and `dmm` are [roles](../../stations/roles.md): the names that tests use for the instruments. `type` is the kind of instrument. `mock: true` replaces it with a [mock](../../stations/mocks.md), and `mock_config` gives the values its methods return.

## Instruments from TesterKit

TesterKit makes a pytest fixture for each role, with the same name. Delete your own `psu` and `dmm`, and keep `supply`:

```python
# tests/conftest.py
import pytest


@pytest.fixture
def supply(psu):
    """The power supply with a current limit, switched off after the test."""
    psu.set_current_limit(0.5)
    yield psu
    psu.disable_output()
```

`supply` now gets `psu` from the station. The tests don't change for this. If you leave `psu` or `dmm` in `conftest.py`, the run stops before the first test and names the one to delete.

## Fixture file

This fixture is the hardware between the bench and the board. Create the folder `fixtures` and this file:

```yaml
# fixtures/board_fixture.yaml
name: Power board fixture
parts: [power_board]
connections:
  vin_source:
    uut_pin: VIN
    instrument_role: psu
    instrument_channel: "1"
  vout_measure:
    uut_pin: VOUT
    instrument_role: dmm
    instrument_channel: "1"
```

Each entry under `connections` is a wire: a pin from the part file, and the instrument and channel it goes to. Name both files in `testerkit.yaml`:

```yaml
# testerkit.yaml
name: "first_board"
data_dir: "data"
mock_instruments: true
default_sequence: power_board
default_station: bench_01
default_fixture: board_fixture
```

## Connections

The part file puts `rail_3v3` at pin `VOUT`, and the fixture file connects that pin to `dmm`. `connections.for_characteristic("rail_3v3")` gives the test this [connection](../../fixtures/connections.md), and the test measures in a loop over it:

```python
# tests/test_board.py
import time


def test_input_current(supply, verify):
    supply.set_voltage(5.0)
    supply.enable_output()
    time.sleep(0.5)  # until the board has settled
    verify("i_in", supply.measure_current())


def test_rail(supply, verify, connections, vin):
    supply.set_voltage(vin)
    supply.enable_output()
    time.sleep(0.5)  # until the rail has settled
    for connection in connections.for_characteristic("rail_3v3"):
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("rail_3v3", reading)
```

`connections` is a pytest fixture from TesterKit, with the wiring from the fixture file. The loop runs once here, because one wire goes to the pin. `connection.instrument` is the multimeter on that wire, and the test [passes it the channel](../../fixtures/use-connections.md#connection-loop) from the fixture file.

`test_input_current` uses `supply` directly, so its reading is saved without a pin.

Run it:

```bash
pytest -v
```

```text
sequences/power_board.yaml::input_current PASSED                         [ 25%]
sequences/power_board.yaml::rail[vin=4.5] PASSED                         [ 50%]
sequences/power_board.yaml::rail[vin=5.0] PASSED                         [ 75%]
sequences/power_board.yaml::rail[vin=5.5] PASSED                         [100%]
```

`testerkit show` now has `Station: bench_01`. It also lists `observed` lines, which are [recorded driver calls](../../stations/recorded-calls.md). To see where a reading was taken, write the run to a file:

```bash
testerkit show <run id> -f json -o reports/board.json
```

In that file, each `rail_3v3` has, among others:

```text
"characteristic": "rail_3v3",
"uut_pin": "VOUT",
"fixture_connection": "vout_measure",
"instrument_role": "dmm",
"instrument_channel": "1",
```

## Missing piece

The board has one set of limits. While it is new, you may want wider ones, and in production tighter ones. The [next lesson](profiles-and-phases.md) adds them without a copy of the sequence.

## Related pages

- [Instruments](../../stations/instruments.md): what TesterKit does with them during a run.
- [Prompts](../../tests/prompts.md): ask the operator to connect the board.
- [`06-station-instruments`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments): a similar project to download.
