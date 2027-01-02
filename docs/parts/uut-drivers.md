# UUT drivers

A UUT driver is the Python class that talks to the unit under test itself, for example over the serial port of a board. The [part](parts.md) names it, and you write it, as you do the [drivers](../stations/drivers.md) for your instruments.

With it, a test can ask the board for its firmware version, and TesterKit can read the board's serial number instead of asking for it. A unit without a data connection needs no UUT driver.

## UUT driver

Name the class at the top of the part file:

```yaml
# parts/buck_3v3.yaml
part_number: DEMO-BUCK-3V3
revision: A
driver: drivers.board.PowerBoard
```

`drivers.board.PowerBoard` is the class `PowerBoard` in `drivers/board.py`. TesterKit finds it [from the project folder](../stations/drivers.md#driver-path). This driver uses [pySerial](https://pyserial.readthedocs.io/en/latest/), a library for serial ports, and a board that answers `SN?`, `PN?` and `VER?` with its serial number, part number and firmware version. Replace the commands with your board's own:

```python
# drivers/board.py
import serial


class PowerBoard:
    """The board's serial port, 115200 baud, one line per command and answer."""

    def __init__(self, port: str) -> None:
        self.port = port
        self.link = None

    def connect(self) -> None:
        self.link = serial.Serial(self.port, 115200, timeout=1)
        self.serial_number = self.ask("SN?")
        self.part_number = self.ask("PN?")

    def disconnect(self) -> None:
        if self.link:
            self.link.close()

    def ask(self, command: str) -> str:
        self.link.write(f"{command}\n".encode())
        return self.link.readline().decode().strip()
```

TesterKit creates one object before the first test and calls `connect()` if the class has it. At the end it calls `disconnect()`, or `close()` if there is no `disconnect()`.

**The board must answer before the bench powers it,** because it is connected before the station's instruments. This suits a board with its own supply, or one powered over USB. If yours can't, leave out `driver` and talk to the board from a [pytest fixture in `conftest.py`](https://docs.pytest.org/en/stable/explanation/fixtures.html).

**A driver that can't be imported doesn't stop the run,** for example because its name is misspelled, its folder [isn't searched](../stations/drivers.md#driver-path) or pySerial isn't installed. `testerkit validate` doesn't report it, and the run prints only a warning. The unit is then not checked, and `uut` is `None`:

```text
UserWarning: UUT driver 'drivers.board.PowerBord' could not be imported
```

## uut fixture

`uut` is a pytest fixture from TesterKit, an object that a test receives by naming it as an argument. It is the connected driver, the same object for all tests of the run:

```python
# tests/test_firmware.py
def test_firmware_version(uut) -> None:
    """The board runs firmware 2.x."""
    assert uut.ask("VER?").startswith("2.")
```

If the part has no `driver`, or there is no part, `uut` is `None`.

**With mock instruments, the unit is replaced by a mock too.** Its methods then return `None`, so this test fails. Give the answer in the step's [`mocks`](../stations/mocks.md):

```yaml
# sequences/firmware.yaml
steps:
  - name: firmware_version
    test: tests/test_firmware.py::test_firmware_version
    mocks:
      - {target: uut.ask, return_value: "2.1.0"}
```

## Address

The address belongs to the place where the unit is plugged in, so add it at the top of the [fixture file](../fixtures/fixtures.md), which says how the unit is wired:

```yaml
# fixtures/buck_3v3_bench.yaml
uut_resource_name: /dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A10KZP45-if00-port0
```

On Linux, a path under `/dev/serial/by-id/` stays with the adapter, while `/dev/ttyUSB0` can change when you replug it. If each board has its own USB chip, use the path under `/dev/serial/by-path/`, which stays with the USB socket. On Windows, write the port, such as `COM3`.

A run opens this port and sends the driver's commands to whatever is connected there, so put your own in. TesterKit passes the text to the class as its only argument. Without `uut_resource_name`, it creates the class with no argument.

- For several units at once, each [site](../fixtures/sites.md) can have its own.
- For a second copy of the fixture, its [asset file](../stations/assets.md) can replace it.

If the connection fails, no test runs:

```text
ERROR: parts/buck_3v3.yaml: driver: the unit's driver 'drivers.board.PowerBoard' could not connect: [Errno 2] could not open port /dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A10KZP45-if00-port0: [Errno 2] No such file or directory: '/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A10KZP45-if00-port0'
  Fix: check the fixture's uut_resource_name and the cabling, or run with --mock-instruments
```

Messages on this page show the path shortened.

## Reported identity

After `connect()`, TesterKit reads these attributes, if the driver has them:

| Attribute | What TesterKit does with it |
|---|---|
| `serial_number` | uses it for the run, without a question |
| `part_number`, `revision` | compares them with the part file and with what you gave |

This run in the phase `production` was started without `--uut-serial-number`, and nobody was asked. `testerkit runs` lists it; some columns are left out:

```text
Run ID         UUT Serial      Station              Outcome    Phase
f2180296-888a  PB-0001         Bench 01             passed     production
```

A serial number that you give as well must be the same, or no test runs:

```text
ERROR: serial_number: the unit reports serial 'PB-0001', but --uut-serial-number gave 'PB-0002'
  Fix: scan the right unit, or drop --uut-serial-number (the unit's own serial is used)
```

The same happens if the board is another product:

```text
ERROR: part_number: the unit (drivers.board.PowerBoard) reports part number 'OTHER', but the part file says 'DEMO-BUCK-3V3'
  Fix: connect the right unit, or correct the part number
```

The report never chooses the part, because the part file names the driver.

**With several sites, you are still asked** for each serial number a phase requires, because the question comes before the units are connected. The report is then only compared.

**An empty answer counts as no report,** and so does a value that isn't text, such as a number. The serial number is then handled as for a unit [without a driver](../runs/unit-identity.md#identity-sources).

## Related pages

- [Unit identity](../runs/unit-identity.md): what a run records about the unit.
- [Several products on one bench](../runs/several-products.md): choose and check the right part.
- [pytest fixtures](../reference/pytest-fixtures.md): `uut` and the others.
