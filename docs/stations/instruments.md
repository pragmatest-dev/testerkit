# Instruments

An instrument is a device that a test uses, such as a power supply or a multimeter. You list the instruments of a bench in its [station file](stations.md), and TesterKit connects the ones your tests use, checks them and hands them to the tests.

A test then contains no address and no connection code, and each run is saved with the instruments it used. Without a station file, you define your instruments yourself in `conftest.py`, pytest's file for shared definitions, and TesterKit neither checks nor reserves them.

This station has two instruments:

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  psu:
    type: psu
    driver: drivers.bench.PSU
    resource_name: "TCPIP0::192.168.1.101::inst0::INSTR"
  dmm:
    definition: keysight_technologies_34461a
    driver: drivers.bench.DMM
    resource_name: "TCPIP0::192.168.1.102::inst0::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
```

This test uses both:

```python
# tests/test_rail.py
import time

V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail(psu, dmm, verify):
    try:
        psu.set_voltage(5.0)
        psu.set_current_limit(0.5)
        psu.enable_output()
        time.sleep(0.5)  # until your rail has settled
        verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
    finally:
        psu.disable_output()
```

**This controls real instruments.** Before you run it, put your own addresses in the station file. Check that 5 V and 0.5 A suit your board, and that the rail settles within the wait. [Mocks](#mocks) shows how to run it without them.

`psu` and `dmm` are the names in the station file. For each name there, TesterKit creates a [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are), which gives the connected instrument to a test that has the name as an argument. `set_voltage` and `measure_dc_voltage` are methods of your own driver classes. [`verify`](../tests/measurements.md) is from TesterKit.

## Roles

`psu` and `dmm` are [roles](roles.md), the names of the instruments on this bench. On a bench with another multimeter, the station file has a different `dmm` and the test stays the same.

Define a name in the station file or in `conftest.py`, not in both. With both, no test runs, because the test would read one instrument while the run is saved with the other. The paths are shortened here and below:

```text
ERROR: stations/bench_01.yaml: instruments.dmm: `dmm` is a fixture in conftest.py and an instrument in stations/bench_01.yaml: a test reads from the conftest.py fixture, while the run records the station's instrument
```

## Drivers

A [driver](drivers.md) is the Python class that talks to the instrument. `drivers.bench.DMM` is the class `DMM` in the project's file `drivers/bench.py`. TesterKit comes with no drivers: you use one from a library or write your own.

## Connection

TesterKit connects the instruments before the first test, and only those the selected tests use. The rest of the bench can be switched off. At the end of the run it disconnects them, which switches an output off only if your driver does so.

A driver that can't connect stops the run, before any test has run:

```text
ERROR: stations/bench_01.yaml: instruments.dmm: instrument at TCPIP0::192.168.1.102::inst0::INSTR could not connect: [Errno 111] Connection refused
  Fix: check the address, the cabling and that the instrument is on, or run with --mock-instruments
```

Some drivers connect without an answer from the instrument. [Bring a driver](bring-a-driver.md#own-class) shows how to make yours ask.

The exception is a test that asks for an instrument while it runs, with TesterKit's fixture `instrument`, as in `instrument("dmm")`. TesterKit then connects it at that moment, and a failure ends the run there.

## Identity

`definition` names the [file that describes the model](instrument-definitions.md):

```yaml
# instruments/keysight_technologies_34461a.yaml
manufacturer: Keysight Technologies
model: "34461A"
type: dmm
```

After connecting, TesterKit compares the model that the instrument reports with the one in that file. If another model answers at the address, no test runs. [Identity checks](identity-checks.md) has the message, and what happens when an instrument doesn't say who it is.

## Reservation

While a test runs, the instruments it takes are [reserved](reservation.md): another test on the same computer that needs one waits. For example, two boards tested side by side can share one multimeter.

## Mocks

With `pytest --mock-instruments`, TesterKit connects nothing and gives each test a [mock](mocks.md), an object that takes the place of the driver and returns the values in `mock_config`. Every `measure_dc_voltage()` above then returns 3.31. [Outside the `development` phase](../profiles/policies.md#mocks-and-auto-answers), a run doesn't start with mocks.

## Recorded data

Each run saves every role of the station once, with its address and driver. For the instruments it connected, it also saves the manufacturer, model, serial number, firmware and [calibration](calibration.md) dates as far as they are known. The JSON report lists them under `instruments`:

```bash
testerkit show <run id> -f json
```

A measurement names its instrument when the test takes it at a [connection](../fixtures/use-connections.md) of a fixture file, which says how the board is wired: in a loop over the connections, or with `connection=`. The measurement in the test above names none.

TesterKit also saves readings and settings made through the driver, including those the test doesn't judge: see [Recorded driver calls](recorded-calls.md).

## Related pages

- [Stations](stations.md): the file that lists the instruments.
- [Roles](roles.md): names that work on every bench.
- [Bring a driver](bring-a-driver.md): use a library's class or write one.
- [Assets](assets.md): one physical instrument, with its serial number and calibration.
