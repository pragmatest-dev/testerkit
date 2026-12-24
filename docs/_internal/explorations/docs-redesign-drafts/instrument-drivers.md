# Instrument drivers

A driver is a Python class that talks to one kind of instrument. You bring it; TesterKit comes with none.

This page is for whoever connects a new instrument. It shows what the class needs, how to use PyVISA, PyMeasure or a vendor's own library inside it, and which calls TesterKit records. If somebody on your team already wrote a class for the instrument, use that: any class works, and it doesn't have to inherit from anything.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), 2026-12-23. Not run again on `e48fa091`. No instrument was attached: the PyVISA, PyMeasure, shared-library and serial examples ran against simulated instruments on the same PC. PyVISA 1.16, pyvisa-py 0.8.1, PyMeasure 0.16.0, pySerial 3.5. The NI-DMM example was **not run**: it needs NI's runtime. Its calls come from the library's documentation.

## The smallest driver

```python
# drivers/bench.py
import pyvisa


class DMM:
    def __init__(self, resource: str) -> None:
        self.resource = resource

    def connect(self) -> None:
        self._visa = pyvisa.ResourceManager().open_resource(
            self.resource, read_termination="\n", write_termination="\n", timeout=2000
        )

    def disconnect(self) -> None:
        self._visa.close()

    def query(self, command: str) -> str:
        return self._visa.query(command)

    def measure_dc_voltage(self) -> float:
        return float(self.query("MEAS:VOLT:DC?"))
```

Name it in the instrument's file, and give the address in the [station file](stations.md):

```yaml
# instruments/tutorial_dmm.yaml
manufacturer: Tutorial
model: "DMM-1"
type: dmm
driver: drivers.bench.DMM
```

pytest has to find the `drivers` folder. Add your project folder to its search path ([`pythonpath`](https://docs.pytest.org/en/stable/reference/reference.html#confval-pythonpath) in the pytest documentation):

```toml
# pyproject.toml
[tool.pytest.ini_options]
pythonpath = ["."]
```

This is all TesterKit does with the class:

| When | What it calls |
|---|---|
| Before the first step | `DMM(resource_name)`, then `connect()` if there is one |
| Next | Asks who it is, see below |
| During the run | Whatever your tests call. Every test gets the same object |
| At the end | `disconnect()`, or `close()` if there's no `disconnect` |

## Let it say who it is

TesterKit [checks that the right instrument is connected](serial-numbers-and-calibration.md#catch-the-wrong-instrument). It can do that only if the driver helps, in one of two ways:

- a `query` method, as above. TesterKit sends `*IDN?` through it.
- attributes named `manufacturer`, `model`, `serial` and `firmware`, for an instrument that doesn't know `*IDN?`.

Point the `dmm` role at the supply by mistake, and no step runs:

```text
dmm: the instrument at 'TCPIP::192.168.1.101::INSTR' is not the one the role declares
(model: expected 'DMM-1', found 'PSU-1').
```

With neither, you get a warning and the run goes on with the wrong instrument.

## Name the methods so they are recorded

TesterKit saves what your driver reads and sets, so you can look at it later even if the test didn't record it. It goes by the start of the method's name:

| The name starts with | Saved as |
|---|---|
| `measure_`, `read_`, `get_`, `query_`, `fetch_` | A reading |
| `set_`, `write_` | A setting |
| `configure_`, `setup_`, `init_` | A change of configuration |
| Anything else | Not saved |

So `measure_dc_voltage()` is saved and `rail()` isn't. Neither is a property such as `dmm.voltage`, nor a bare `dmm.query(...)`. Nothing warns you.

A driver class that comes straight from a library TesterKit knows, such as PyMeasure or NI's modular instruments, follows that library's own names instead. Once you write a class of your own around it, the table applies.

This is a trace of the bench. What the test judges is still what you pass to [`verify` or `measure`](../build-tests/record-a-value.md).

## Use a library somebody else wrote

Look for a ready driver before you write commands by hand. The three usual choices:

| Library | Good for | You also need |
|---|---|---|
| [PyVISA](https://pyvisa.readthedocs.io/en/latest/introduction/communication.html) | Any instrument with text commands. You write the commands | A [VISA library](find-and-address-instruments.md#install-a-visa-library) |
| [PyMeasure](https://pymeasure.readthedocs.io/en/latest/tutorial/connecting.html) | Models on its list. The commands are done for you | The same, and `pip install "testerkit[pymeasure]"` |
| The vendor's own, such as [nidmm](https://nidmm.readthedocs.io/en/latest/nidmm.html) | Cards and modules with no text commands | The vendor's runtime |

### PyMeasure

A PyMeasure class can be named as the `driver` directly. But it has no `manufacturer`, `model` or `query`, so TesterKit can't check it: a wrong meter gives only a warning. A small class around it fixes that, and gives your tests the method names they already use:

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

> **Check that the property exists.** Python accepts `psu.voltage = 5.0` on any object. If the library's class has no such property, nothing is sent and nothing complains. The `KeysightE36312A` in PyMeasure 0.16 is one of these: its supply is set through `psu.ch_1.voltage_setpoint`.

### A vendor's Python package

```python
# drivers/ni.py
import nidmm


class Meter:
    def __init__(self, resource: str) -> None:
        self.resource = resource

    def connect(self) -> None:
        self._session = nidmm.Session(self.resource)
        self._session.configure_measurement_digits(nidmm.Function.DC_VOLTS, 10.0, 5.5)
        self.manufacturer = self._session.instrument_manufacturer
        self.model = self._session.instrument_model
        self.serial = self._session.serial_number

    def disconnect(self) -> None:
        self._session.close()

    def measure_dc_voltage(self) -> float:
        return self._session.read()
```

The address is the name NI gives the device, such as `Dev1`.

### A vendor's DLL

Some instruments come with only a DLL and a header file. Python's own [`ctypes`](https://docs.python.org/3/library/ctypes.html) can call it. You have to state the types from the header, because a wrong one gives a wrong number and not an error:

```python
# drivers/stage.py
import ctypes


class Stage:
    manufacturer, model, serial = "Example", "ST-1", "ST001"

    def __init__(self, resource: str) -> None:
        self._lib = ctypes.CDLL(resource)
        self._lib.get_position.argtypes = [ctypes.c_double]
        self._lib.get_position.restype = ctypes.c_double

    def measure_position(self) -> float:
        return self._lib.get_position(0.0)
```

Here `resource_name` is the path of the DLL. The DLL must be built for the same kind of Python: a 32-bit DLL doesn't load in 64-bit Python. Writing the serial number in the class, as here, checks nothing. Read it from the instrument if the DLL can.

> **Draft note.** Run with a function from the system's C maths library in place of `get_position`.

## Things that aren't instruments

The board's serial console, a CAN bus, an SSH login and a flashing tool all fit the same pattern: a class, a role, an address.

```python
# drivers/console.py
import serial


class Console:
    def __init__(self, resource: str) -> None:
        self.resource = resource

    def connect(self) -> None:
        self._port = serial.Serial(self.resource, baudrate=115200, timeout=2)

    def disconnect(self) -> None:
        self._port.close()

    def send(self, command: str) -> str:
        self._port.write(command.encode() + b"\n")
        reply = self._port.readline()
        if not reply.endswith(b"\n"):
            raise TimeoutError(f"no reply to {command!r}")
        return reply.decode().strip()

    def get_version(self) -> str:
        return self.send("version")
```

```yaml
# stations/bench_1.yaml (under instruments:)
  uut_console:
    type: other
    driver: drivers.console.Console
    resource_name: "/dev/ttyUSB0"
```

Without a `definition`, the `driver` goes on the role itself, and a `type` is needed.

| To talk over | Common library | `resource_name` |
|---|---|---|
| Serial | [pySerial](https://pyserial.readthedocs.io/en/latest/shortintro.html) | `/dev/ttyUSB0`, or `COM3` on Windows |
| CAN | [python-can](https://python-can.readthedocs.io/en/stable/) | The channel, such as `can0` |
| SSH | [Paramiko](https://docs.paramiko.org/en/stable/api/client.html) | The host name |
| A flashing tool | [`subprocess.run`](https://docs.python.org/3/library/subprocess.html#subprocess.run) with `check=True` and a `timeout` | The programmer's serial number |

> **Always set a timeout,** and raise an error when it runs out. pySerial's `readline()` returns an empty answer after a timeout, not an error. An empty answer that your test takes for a reading hides a dead board.

If the driver belongs to the unit and not to the bench, name it with `driver:` in the part file. Tests then get it as `uut`.

## Good to know

- **A setting may not have arrived when the call returns.** `write` only sends. If the next line reads another instrument, it can read too early. End `enable_output` with `self.query("*OPC?")`, which waits until the supply is done.
- **PyMeasure's `shutdown()` isn't called for you.** Turn outputs off in a [cleanup step](../build-tests/order-dependencies-and-stopping.md).
- **Some methods are never recorded,** whatever they return: `connect`, `disconnect`, `close`, `shutdown` and `reset`.
- **A driver that can't be imported stops the run,** if a test uses it.
- **Mocks don't run your driver.** [Mock instruments](../build-tests/mock-instruments.md) take its place, so test a driver on the real thing.
- **TesterKit has base classes, and you don't need them.** `testerkit.instruments.visa.VisaInstrument` does the PyVISA part of the first example for you.
- **A library with its own naming can have its own recording rules,** through a plugin in the `testerkit.observers` group.

WAITS: a reference page for `testerkit.observers`. It is the entry point for plugin authors (Y135); link to the page when it exists.
