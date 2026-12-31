# Drivers

A driver is the Python class that talks to an instrument, such as a class `DMM` whose method `measure_dc_voltage()` reads a multimeter.

TesterKit comes with no drivers. You bring the class, from a library or your own, and it needs no TesterKit code in it. TesterKit creates one object of it for each instrument of a run, connects it and gives it to your tests.

## Driver

A driver for a multimeter can have these methods. [Bring a driver](bring-a-driver.md#own-class) has the code inside them:

```python
# drivers/bench.py (outline)
class DMM:
    def __init__(self, resource: str) -> None: ...
    def connect(self) -> None: ...
    def disconnect(self) -> None: ...
    def query(self, command: str) -> str: ...
    def measure_dc_voltage(self) -> float: ...
```

The [station file](stations.md) names the class and the address:

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  dmm:
    type: dmm
    driver: drivers.bench.DMM
    resource_name: "TCPIP0::192.168.1.102::inst0::INSTR"
```

With this file, a run talks to a real instrument at that address, so put your own there. This is what TesterKit does with the class:

| When | What TesterKit does |
|---|---|
| Before the first test | `DMM("TCPIP0::192.168.1.102::inst0::INSTR")`, then `connect()` if the class has it |
| Right after | Asks for the [identity](#reported-identity) |
| During the run | Gives the same object to every test that uses `dmm` |
| At the end | `disconnect()`, or `close()` if there is no `disconnect()` |

So a class needs one thing: it can be created with the address as its only argument. An error in `connect()` stops the run before the first test. An error in `disconnect()` is a warning, and the results stay as they are.

**TesterKit never switches an output off by itself.** Do it in the test's [cleanup](../tests/write-a-test.md#safe-exit). In `disconnect()`, it can also switch off an output that [another run is using](reservation.md#waiting).

## Driver sources

- **A library.** PyMeasure, for example, has classes for many bench instruments.
- **The manufacturer's Python package.**
- **Your own class,** like the one above.

A role with a `resource_name` and no driver, on the role or in its definition, gives the test the object that [PyVISA](https://pyvisa.readthedocs.io/en/latest/), a Python library for sending commands to instruments, makes for that address. You then write the commands in the test. This needs a [VISA library](addresses.md#resource-name).

[Bring a driver](bring-a-driver.md) shows a library's class and your own for the same meter.

## Driver path

`driver` is the class's import path, the same words you would write in an `import`:

- `drivers.bench.DMM` is the class `DMM` in `drivers/bench.py` of your project.
- `pymeasure.instruments.keithley.KeithleyDMM6500` is a class from PyMeasure, named without any code of yours.

Write it in the station file, or in the [instrument definition](instrument-definitions.md) to use it for every instrument of that model. The station file wins if both have one.

In a project with a [`testerkit.yaml`](../reference/project-file.md), the project folder is importable, so `drivers/` needs no setting, and neither does any other module or package in that folder. This holds in a test run and in every `testerkit` command.

The project folder is searched last, after the `pythonpath` entries, the installed packages and the standard library. A module of yours with the name of one of those, such as `serial.py`, is not the one that is imported: give it another name.

A module in another folder, such as `src/`, needs pytest's [`pythonpath`](https://docs.pytest.org/en/stable/reference/reference.html#confval-pythonpath):

```toml
# pyproject.toml
[tool.pytest.ini_options]
pythonpath = ["src"]
```

A driver that can't be found stops the run before the first test (the path is shortened):

```text
ERROR: stations/bench_01.yaml: instruments.dmm.driver: driver 'drivers.bench.DMM' could not be loaded: No module named 'drivers'
  Fix: correct the import path, or install the package that provides it
```

## Reported identity

A driver can tell TesterKit which instrument it is connected to. All of this is optional:

| The driver has | TesterKit uses it for |
|---|---|
| `manufacturer`, `model`, `serial`, `firmware` | The [identity check](identity-checks.md) and the saved run |
| `query()` | The same, from the reply to `*IDN?`, when the attributes don't give a manufacturer with a model or serial number |
| `cal_due` | The [calibration date](calibration.md#date-sources) saved with the run |

## Commands sent

`*IDN?`, the standard identity question, is the only command TesterKit sends by itself, and it sends it through your `query()`. Everything else the instrument receives comes from the driver: when it connects and disconnects, when TesterKit reads its [identity](#reported-identity), when a [route](../fixtures/routes.md) is switched, and when your tests call it.

Your tests call the driver's methods with their own names and arguments, and get back what they return. TesterKit [records some of these calls](recorded-calls.md) by their names.

## Related pages

- [Bring a driver](bring-a-driver.md): use a library's class or write your own.
- [Recorded driver calls](recorded-calls.md): which method names are saved.
- [Addresses](addresses.md): what to write as `resource_name`.
- [Mocks](mocks.md): objects that take the place of a driver and return the values you gave them.
