# Bring a driver

At the end of this page, a test reads a multimeter through a class from a library, or through a class you wrote. You need a project, the meter's [address](find-instruments.md) and the idea of a [driver](drivers.md).

The example is a Keithley DMM6500 at `TCPIP0::192.168.1.103::inst0::INSTR`. **These files control a real instrument,** so put your own address in place of that one. The page only takes readings and switches no output on.

## Library driver

[PyMeasure](https://pymeasure.readthedocs.io/en/latest/) has a class for this meter. Install it, with `pyvisa-py` for the connection unless you have the VISA software of an instrument manufacturer:

```bash
pip install "testerkit[pymeasure]" pyvisa-py
```

`pymeasure.instruments.keithley.KeithleyDMM6500` works as a `driver` without any code of yours. But it has no `query` method and no `manufacturer`, so TesterKit can't check which meter answers, and the class itself doesn't ask. A small class on top of it does both:

```python
# drivers/meter.py
from pymeasure.instruments.keithley import KeithleyDMM6500


class DMM(KeithleyDMM6500):
    def connect(self) -> None:
        self.query("*IDN?")  # raises an error here if the meter doesn't answer

    def query(self, command: str) -> str:
        return self.ask(command).strip()

    def measure_dc_voltage(self) -> float:
        self.measure_voltage(max_voltage=10)
        return self.voltage
```

`ask`, `measure_voltage` and `voltage` are PyMeasure's. Its `measure_voltage` only sets the meter up, here to the 10 V range, and `voltage` takes the reading. The class also sends a command, `*LANG SCPI`, when it is created.

## Own class

The same meter with PyVISA, without a ready class. This goes in the same file, instead of the class above:

```python
# drivers/meter.py
import pyvisa


class DMM:
    def __init__(self, resource: str) -> None:
        self.resource = resource

    def connect(self) -> None:
        self._visa = pyvisa.ResourceManager().open_resource(
            self.resource, read_termination="\n", write_termination="\n", timeout=5000
        )
        self.query("*IDN?")  # raises an error here if the meter doesn't answer

    def disconnect(self) -> None:
        self._visa.close()

    def query(self, command: str) -> str:
        return self._visa.query(command)

    def measure_dc_voltage(self) -> float:
        return float(self.query("MEAS:VOLT:DC?"))
```

Keep the question in `connect()`. Some connections open without an answer from the instrument. The run would then start with the meter switched off, and fail at the first reading. Change no settings there, because [another run may be using the meter](reservation.md#waiting).

Start the names of methods that read with `measure_` and of those that set with `set_`, so that TesterKit [records them](recorded-calls.md).

## Identity methods

`query` lets TesterKit ask `*IDN?`. Write the model exactly as the meter reports it, the second of the four fields in its reply:

```yaml
# instruments/keithley_dmm6500.yaml
manufacturer: Keithley
model: "MODEL DMM6500"
type: dmm
driver: drivers.meter.DMM
```

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  dmm:
    definition: keithley_dmm6500
    resource_name: "TCPIP0::192.168.1.103::inst0::INSTR"
```

For an instrument that doesn't know `*IDN?`, set `self.manufacturer`, `self.model` and `self.serial` in `connect()`, with values read from the instrument. Values typed into the class check nothing.

## Vendor libraries

A manufacturer's Python package or DLL fits the same class: open it in `connect()`, close it in `disconnect()`, and call it in your methods. `resource_name` can be any text it needs, such as `Dev1` or `COM3`. Python's [`ctypes`](https://docs.python.org/3/library/ctypes.html) calls a DLL.

On a computer without the package, `testerkit validate` reports that the driver can't be loaded. To let the file load there, import the package like this:

```python
try:
    import nidaqmx
except ImportError:
    nidaqmx = None
```

## Driver check

Let pytest find the `drivers` folder, with the [`pythonpath` setting](drivers.md#driver-path). Then check the files, which connects nothing:

```bash
testerkit validate
```

```text
instruments/keithley_dmm6500.yaml passed
stations/bench_01.yaml passed
testerkit.yaml passed

3 passed, 0 failed
```

A driver that can't be loaded is an error here. A missing `pythonpath` setting shows only when pytest starts. Then connect a DC voltage below 10 V, such as a battery, to the meter's voltage input and take one reading:

```python
# tests/test_meter.py
def test_meter(dmm, measure):
    measure("v_in", dmm.measure_dc_voltage(), unit="V")
```

```bash
pytest --no-mock-instruments tests/test_meter.py
```

`testerkit show` with the run's ID then prints the reading:

```text
Measurements:
  v_in: 3.31 V [done]
```

If pytest warns `could not query instrument identity`, the meter wasn't checked: look at `query`. If the run stops because the instrument is [not the one the role declares](identity-checks.md#mismatch), the message has the model that the meter reported.

## Related pages

- [Real instruments](../get-started/tutorial/real-instruments.md): the same step in the tutorial.
- [Find instruments](find-instruments.md): get the address.
- [Mocks](mocks.md): run the test without the meter.
