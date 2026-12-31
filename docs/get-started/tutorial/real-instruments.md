# 8. Real instruments

You connect the project to a real multimeter and a real power supply, and make a production run. You need both instruments on the network, and the project from [lesson 7](profiles-and-phases.md). With only a multimeter, you can come here from the [Quickstart](../quickstart.md) and stop after [One meter](#one-meter).

**From here on, the tests control real instruments.** Leave the board disconnected until the page tells you to connect it. The output on this page comes from simulated instruments that answer over the network.

## Starting point

The instruments are [mocks](../../stations/mocks.md): in `conftest.py` after the Quickstart, or in the station file after lesson 7.

## Drivers

A [driver](../../stations/drivers.md) is the Python class that talks to an instrument. TesterKit brings none. This one uses PyVISA, which came with TesterKit. Unless you have the VISA software of an instrument manufacturer, PyVISA needs a second package:

```bash
pip install pyvisa-py
```

Create the folder `drivers` and this file:

```python
# drivers/bench.py
import pyvisa


class Instrument:
    def __init__(self, resource):
        self.resource = resource

    def connect(self):
        self._visa = pyvisa.ResourceManager().open_resource(
            self.resource, read_termination="\n", write_termination="\n", timeout=5000
        )
        self.query("*IDN?")  # raises an error here if the instrument doesn't answer

    def disconnect(self):
        self._visa.close()

    def query(self, command):
        return self._visa.query(command)


class DMM(Instrument):
    def measure_dc_voltage(self, channel="1"):  # this meter has one input
        return float(self.query("MEAS:VOLT:DC?"))


class PSU(Instrument):
    def set_voltage(self, volts):
        self._visa.write(f"VOLT {volts}")

    def set_current_limit(self, amps):
        self._visa.write(f"CURR {amps}")

    def enable_output(self):
        self._visa.write("OUTP ON")

    def disable_output(self):
        self._visa.write("OUTP OFF")
        self.query("*OPC?")  # raises an error if the supply doesn't answer

    def measure_current(self):
        return float(self.query("MEAS:CURR?"))
```

The methods have the names your tests already use. `VOLT`, `CURR`, `OUTP` and `MEAS` are SCPI commands for a supply with one output. **Compare them with the programming manual of your instruments.** A supply with several outputs also needs the channel in each command.

## Addresses

List the instruments that TesterKit can find:

```bash
testerkit discover
```

An [address](../../stations/addresses.md) looks like `TCPIP0::192.168.1.102::inst0::INSTR`. If yours is missing, see [Find instruments](../../stations/find-instruments.md). Put your own addresses in place of the ones below, and check each one: a wrong address can control somebody else's instrument.

### One meter

This is for a project straight from the Quickstart. After lesson 7, go on to [Two instruments](#two-instruments).

Replace `tests/conftest.py`:

```python
# tests/conftest.py
import pytest
from drivers.bench import DMM


@pytest.fixture
def dmm():
    """The multimeter on the bench."""
    meter = DMM("TCPIP0::192.168.1.102::inst0::INSTR")
    meter.connect()
    yield meter
    meter.disconnect()
```

In `testerkit.yaml`, change `mock_instruments: true` to `mock_instruments: false`, because this project now uses a real meter.

`dmm` now connects before the test and disconnects after it. Run `pytest -v` with the meter's leads touching each other:

```text
E       testerkit.execution.verify.LimitFailure: rail_3v3 = 0.0002 V fails limit 3.2 ≤ rail_3v3 ≤ 3.4 V
```

This failure is what you want to see: the meter answered, with a reading near 0 V. If the meter doesn't answer, the test stops with an error instead, and no reading is saved. Now power your board from its own supply, connect the meter to its 3.3 V rail, and run again. For another voltage, change the limit in `tests/test_example.py`.

[Lesson 1](plain-test.md) continues from here. It replaces `conftest.py` with mock instruments, so keep `drivers/bench.py` for later.

### Two instruments

Replace `mock: true` in the station file with the driver and the address:

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  psu:
    type: psu
    driver: drivers.bench.PSU
    resource_name: "TCPIP0::192.168.1.101::inst0::INSTR"
    mock_config:
      measure_current: 0.05
  dmm:
    type: dmm
    driver: drivers.bench.DMM
    resource_name: "TCPIP0::192.168.1.102::inst0::INSTR"
    mock_config:
      measure_dc_voltage: 3.31
```

`drivers.bench.PSU` is the class `PSU` in `drivers/bench.py`. `mock_config` stays, for runs with `--mock-instruments`.

In `testerkit.yaml`, change `mock_instruments: true` to `mock_instruments: false`.

## Station check

This connects both instruments, asks who they are, and switches nothing on:

```bash
testerkit station check
```

```text
station: bench_01 (default_station)
  psu: reachable; identity reported; calibration none, no date
  dmm: reachable; identity reported; calibration none, no date
```

Warnings about missing calibration records are left out here. You can [add the dates](../../stations/track-calibration.md) later.

## First real run

The sequence applies up to 5.5 V, and `supply` limits the current to 0.5 A. **Check that both suit your board,** and that its rail settles within 0.5 s.

Run it first with nothing connected to the supply or the meter:

```bash
pytest -v
```

`testerkit show` with the run's ID then prints, in part:

```text
Measurements:
  i_in: 0 A [passed]  limit <= 0.1
  rail_3v3: 0.0002 V [failed]  limit 3.135 to 3.465  at vin=4.5
  rail_3v3: 0.0002 V [failed]  limit 3.135 to 3.465  at vin=5
  rail_3v3: 0.0002 V [failed]  limit 3.135 to 3.465  at vin=5.5
```

Watch the supply. Its output comes on for each test, and must be off at the end. To stop a run, press Ctrl-C once: `supply` still switches the output off. [Other ways to stop](../../runs/stop-a-run.md) can leave it on. `rail` fails because there is no rail. `input_current` passes at 0 A, because its limit has only a high end. If an instrument stops answering, the steps after the error are skipped; a failed reading stops nothing.

Then connect the supply to the board's input and the meter to its 3.3 V rail, and run again with the board's serial number:

```bash
pytest -v --uut-serial-number PB-0001
```

The readings are now the board's:

```text
Measurements:
  i_in: 0.0521 A [passed]  limit <= 0.1
  rail_3v3: 3.311 V [passed]  limit 3.135 to 3.465  at vin=4.5
  rail_3v3: 3.312 V [passed]  limit 3.135 to 3.465  at vin=5
  rail_3v3: 3.313 V [passed]  limit 3.135 to 3.465  at vin=5.5
```

## Production run

Production requires [committed files](../../profiles/policies.md#committed-test-files), so that each result belongs to a known version of the tests. If git was installed, the Quickstart made the project a git repository. If not, install git and run `git init` first:

```bash
git add .
git commit -m "Power board test"
```

If git asks who you are, set your name and email as it says, and repeat the commit. Rehearse, then run:

```bash
pytest -v --test-profile production --uut-serial-number PB-0001 --rehearse
pytest -v --test-profile production --uut-serial-number PB-0001
```

Both list the policies at the start, such as `requires require_uut_serial_number`. Both are saved as `production`. The first is marked as a rehearsal, so only the second counts. If you leave out the [serial number](../../runs/unit-identity.md), the run asks for it.

The [next lesson](results.md) reads the results.

## Related pages

- [Bring a driver](../../stations/bring-a-driver.md): use a class from a library instead.
- [Set up a station](../../stations/set-up-a-station.md): let TesterKit scan the bench and write the station file.
- [Production setup](../../profiles/production-setup.md): calibration, required inputs and the rest.
