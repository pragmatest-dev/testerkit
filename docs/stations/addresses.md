# Addresses

An instrument's address is the text its driver uses to reach it, such as `TCPIP::192.168.1.102::INSTR`. In TesterKit the setting is called `resource_name`, the term that VISA, the common standard for controlling instruments, uses for this text.

The address belongs to the bench. It is in the station file, so when an instrument moves to another port or network address, you change one line and no test.

## Resource name

The address is part of a [role](roles.md), an instrument's entry in the [station file](stations.md#station-file). This is part of one from the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), whose instruments are [mocks](mocks.md), objects that take the place of the drivers:

```yaml
# stations/bench_01.yaml (under instruments:)
dmm:
  type: dmm
  driver: drivers.DMM
  resource_name: TCPIP::192.168.1.102::INSTR
```

When a run connects a real `dmm`, TesterKit creates the class in `driver` with this text as its only argument, `DMM("TCPIP::192.168.1.102::INSTR")`. It passes the text on unchanged.

If neither the role nor its [definition](instrument-definitions.md) names a [driver](drivers.md), TesterKit opens the address with PyVISA, the Python library for VISA. Then the address must be a VISA one. This always goes through the `pyvisa-py` package, which you have to install. To use an instrument maker's VISA library, name a driver.

The address says only where an instrument is. What answers there reports its make, model and serial number, and TesterKit [compares them](identity-checks.md) with the files when it can.

## Address forms

The driver decides which form is right. Its documentation says what its class takes.

| Connection | Example | For |
|---|---|---|
| Network | `TCPIP0::192.168.1.102::inst0::INSTR` | a driver that uses VISA |
| Network, fixed port | `TCPIP::192.168.1.102::5025::SOCKET` | a driver that uses VISA |
| GPIB | `GPIB0::5::INSTR` | a driver that uses VISA |
| USB | `USB0::0x2A8D::0x0101::MY12345::INSTR` | a driver that uses VISA |
| Serial port, as VISA | `ASRL3::INSTR`, `ASRL/dev/ttyUSB0::INSTR` | a driver that uses VISA |
| Serial port, by its own name | `COM3`, `/dev/ttyUSB0` | a driver that opens the port itself |
| Device name | `Dev1` | a driver from the maker, such as NI's |

A serial instrument in the station file looks like this:

```yaml
# stations/bench_01.yaml (under instruments:)
load:
  type: electronic_load
  driver: drivers.Load
  resource_name: /dev/ttyUSB0
```

`drivers.Load` stands for a class of your own that opens the port. PyVISA's documentation has [every VISA form](https://pyvisa.readthedocs.io/en/latest/introduction/names.html).

**Write one instrument's address the same way everywhere,** in the form that a [scan](find-instruments.md) prints. `TCPIP::192.168.1.102::INSTR` and `TCPIP0::192.168.1.102::inst0::INSTR` reach the same instrument, but TesterKit compares addresses as text. Written both ways, the instrument counts as two, so [reservation](reservation.md), which keeps two runs off one instrument, doesn't protect it.

## Address per bench

A second bench of the same design has its own addresses, in its [asset](assets.md#station-copies).

A run saves the address of each role with its results.

## Related pages

- [Find instruments](find-instruments.md): list the addresses this computer can see.
- [Drivers](drivers.md): the class that receives the address.
- [Assets](assets.md): the file of one physical bench or instrument.
