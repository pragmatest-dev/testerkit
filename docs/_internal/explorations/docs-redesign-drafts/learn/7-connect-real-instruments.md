# 7. Connect real instruments

Our instrument addresses are buried in `conftest.py`. A second bench with other addresses would need its own copy of the code. In this step we describe the bench in a **station** file, so the same tests run on any bench.

## Say what each instrument is

One file per model. It names the driver to use:

```yaml
# instruments/tutorial_psu.yaml
manufacturer: Tutorial
model: "PSU-1"
type: psu
driver: drivers.bench.PSU
```

```yaml
# instruments/tutorial_dmm.yaml
manufacturer: Tutorial
model: "DMM-1"
type: dmm
driver: drivers.bench.DMM
```

## Say where they're connected

```yaml
# stations/bench_1.yaml
name: "Bench 1"

instruments:
  psu:
    definition: tutorial_psu
    resource_name: "TCPIP::192.168.1.101::INSTR"
  dmm:
    definition: tutorial_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

`psu` and `dmm` are **roles**: the job an instrument does on this bench. Your tests ask for roles, so they never mention a model or an address.

On a real bench, `testerkit discover` lists the instruments it can see, and `testerkit station setup` writes the station file for you.

## Remove psu and dmm from conftest.py

This step is easy to miss. If `conftest.py` still defines `psu` and `dmm`, your tests keep using those and ignore the station. Replace the file:

```python
# tests/conftest.py
# psu and dmm come from the station file
```

## Turn the supply off at the end

The old `conftest.py` also turned the supply off after each test. Nothing does that now, so give the sequence a **cleanup** step. It runs at the end, even if a step before it fails or breaks:

```python
# tests/bench.py
def power_off(psu):
    psu.disable_output()
```

```yaml
# sequences/power_board.yaml
steps:
  - name: output_voltage
    test: tests/test_power_board.py::test_output_voltage
    sweeps:
      - vin: [4.5, 5.0, 5.5]
  - name: input_current
    test: tests/test_power_board.py::test_input_current

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

An **action** does something and judges nothing.

```bash
pytest -v --uut-serial PB-0001
```

```text
station:  bench_1   (the only station definition)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 20%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 40%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 60%]
sequences/power_board.yaml::input_current PASSED                         [ 80%]
sequences/power_board.yaml::power_off PASSED                             [100%]
ConfigWarning: dmm: no calibration record
ConfigWarning: psu: no calibration record
5 passed, 2 warnings in 0.78s
```

The run found the station, and it has a complaint: neither instrument has a calibration record.

## Record the calibration

A model doesn't have a calibration date. One particular meter does. Record each one as an **asset**, by its serial number:

```yaml
# assets/bench_psu.yaml
instrument: tutorial_psu
serial_number: "PSU001"
cal_due: 2027-12-01
```

```yaml
# assets/bench_dmm.yaml
instrument: tutorial_dmm
serial_number: "DMM001"
cal_due: 2027-12-01
```

```bash
pytest -v --uut-serial PB-0001
```

```text
station:  bench_1   (the only station definition)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 20%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 40%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 60%]
sequences/power_board.yaml::input_current PASSED                         [ 80%]
sequences/power_board.yaml::power_off PASSED                             [100%]
5 passed in 0.18s
```

The warnings are gone. Each time it connects, TesterKit reads the `manufacturer`, `model` and `serial` we put in the drivers. It stops if the wrong model answers, and it warns when the calibration is due.

## On your real bench

The tutorial's drivers only pretend. For a real meter you need a class that talks to it, and often somebody has written most of it already. This one uses [PyMeasure](https://pymeasure.readthedocs.io/en/latest/tutorial/connecting.html) for a Keysight 34410A:

```python
# drivers/meter.py
from pymeasure.instruments.agilent import Agilent34410A


class Meter:
    def __init__(self, resource: str) -> None:
        self.resource = resource

    def connect(self) -> None:
        self._meter = Agilent34410A(self.resource)
        self.manufacturer, self.model, self.serial, self.firmware = self._meter.id.split(",")

    def disconnect(self) -> None:
        self._meter.adapter.close()

    def measure_dc_voltage(self) -> float:
        return self._meter.voltage_dc
```

Install it with `pip install "testerkit[pymeasure]"`, and put `driver: drivers.meter.Meter` and the real manufacturer and model in the instrument's file. The tests don't change, because the method still has the name they use.

> **Check each setting on the instrument itself the first time.** Python accepts `supply.voltage = 5.0` on any object. If the class has no `voltage`, nothing is sent, nothing complains, and your supply stays off. PyMeasure's `KeysightE36312A` is one of these: it wants `supply.ch_1.voltage_setpoint = 5.0` and `supply.ch_1.output_enabled = True`.

Your instrument isn't in PyMeasure? [Instrument drivers](../set-up-the-bench/instrument-drivers.md) shows the other ways.

## No bench today?

`pytest --mock-instruments` runs without any hardware. First say what each role should return, in the station file:

```yaml
  dmm:
    definition: tutorial_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config: {measure_dc_voltage: 3.29}
```

Do the same for `psu`, with `measure_current: 0.11`. A role without `mock_config` returns nothing, so its first reading is saved as errored and the run stops, although pytest prints `PASSED` for it. See [Mock instruments](../build-tests/mock-instruments.md).

## Next

The bench and the part are both described. Next we'll connect the two and [run it in production](8-run-it-in-production.md).
