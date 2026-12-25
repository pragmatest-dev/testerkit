<!-- Examples run on main 10486c90, 2026-12-25. -->

# Instruments

An instrument is a piece of equipment that a test uses, such as a power supply, a multimeter or an oscilloscope. You list a bench's instruments in its [station file](stations.md). TesterKit connects them and gives them to your tests.

```yaml
# stations/bench_1.yaml
name: Bench 1
instruments:
  psu:
    type: psu
    driver: drivers.bench.PSU
    resource_name: "TCPIP::192.168.1.101::INSTR"
  dmm:
    definition: keysight_34461a
    driver: drivers.bench.DMM
    resource_name: "TCPIP::192.168.1.102::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
```

```python
# tests/test_rail.py
def test_rail(psu, dmm, verify):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

This test needs a supply and a meter, so it has arguments with their names from the station file. TesterKit passes in both, connected and ready to use. In pytest's terms, it creates a [fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html) for each instrument.

## Roles

`psu` and `dmm` are **roles**: the job an instrument does on the bench. A test asks for a role and never contains a model or an address. On a bench with another meter, the station file has a different `dmm` and the test is the same.

A bench with two meters has two roles, for example `dmm_in` and `dmm_out`.

## Drivers

A driver is the Python class that sends commands to the instrument. `drivers.bench.DMM` is the class `DMM` in the project's file `drivers/bench.py`, and `measure_dc_voltage` is one of its methods.

TesterKit doesn't come with drivers. You can use one from PyMeasure or the manufacturer, or write your own with PyVISA. TesterKit doesn't change what the driver sends to the instrument.

## Connection

TesterKit connects the instruments before the first step, and only those that the selected tests ask for. The rest of the bench can be switched off. It disconnects them at the end of the run.

**Why:** an instrument that is off or at the wrong address is reported before any measurement is made.

## Identity

`definition` names a file that describes the instrument's model. When the instrument is connected, TesterKit asks for its model and serial number and compares them with your files. If they differ, no step runs:

```text
ERROR: dmm: the instrument at 'TCPIP::192.168.1.102::INSTR' is not the one the role declares
(model: expected '34461A', found 'E36312A').
```

**Why:** the station file gives an address, and a different instrument can be connected at it.

If the driver can't report a model, the run continues with a warning.

## Reservation

While a test is running, no other test can use its instruments.

For example, two boards are tested side by side and share one meter. The first board's test uses the meter. The second board's test waits until that one has finished, then takes its own reading. Two separate runs on the same PC also wait for each other.

**Why:** if two tests used the meter at once, one could change its range or function while the other was measuring.

## Simulation

A test can run without its instruments. With `--mock-instruments`, TesterKit connects nothing and replaces each one with a stand-in that returns the values in `mock_config`. Here every reading is 3.31 V.

**Why:** you can write and check a test before the bench is available. Simulated readings say nothing about a board, so a production run doesn't start with them.

## Recorded data

Each run is saved with the instruments it used: role, address, model, serial number and calibration date, as far as they're known. TesterKit also saves the readings a test takes with driver methods such as `measure_dc_voltage`, including those the test doesn't check.

**Why:** a measurement depends on the instrument that made it. The saved run shows which one that was.

## Related pages

- [Stations](stations.md): the bench that the instruments belong to.
- [Instrument definitions](instrument-definitions.md): the file that describes a model.
- [Assets](assets.md): one physical instrument, with its serial number and calibration.
- [Bring your own driver](../../how-to/configuration/custom-drivers.md): use a library or write a class.
