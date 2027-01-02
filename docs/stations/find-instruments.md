# Find instruments

At the end you know which instruments this computer can see, and the [address](addresses.md) of each. You need TesterKit installed and the instruments switched on. No project is needed.

## Scan

Run the scan while no test is running. It asks every VISA instrument it finds for its identity, including one that a test is using.

```bash
testerkit discover
```

This is the output for a bench with three network instruments. They are simulated here, and the list of the computer's own serial ports is left out:

```text
Scanning for instruments...

VISA: Found 3 instrument(s)
------------------------------------------------------------
  Keysight Technologies E36312A (SN: MY61000001) (TCPIP0::192.168.1.101::inst0::INSTR)
  Keysight Technologies 34461A (SN: MY53000001) (TCPIP0::192.168.1.102::inst0::INSTR)
  TCPIP0::192.168.1.110::inst0::INSTR (could not identify)

NI: Not searched. Protocol 'ni' requires nisyscfg, for National Instruments hardware only. Install with: pip install "testerkit[ni]", and NI System Configuration from ni.com

LXI: Not searched. Protocol 'lxi' requires zeroconf. Install with: pip install zeroconf

Next: testerkit station setup
```

The last brackets hold the address, which goes in the station file as `resource_name`. The scan writes no files. [Set up a station](set-up-a-station.md) runs the same scan and writes them.

A test run never scans. It connects only to what your files name, so a new instrument on the bench changes nothing until you add it.

## Backends

The scan uses these backends, each for its own kind of connection. An option limits it to one:

| Backend | Option | Finds | Needs |
|---|---|---|---|
| VISA | `--visa` | the addresses ending in `INSTR` that the computer's VISA library lists | a VISA library: the instrument maker's, or `pyvisa-py` |
| Serial | `--serial` | the computer's serial ports | `pyserial` |
| NI | `--ni` | devices known to NI System Configuration | `nisyscfg`, from `pip install "testerkit[ni]"`, and NI's software |
| LXI | `--lxi` | network instruments that announce themselves within 3 seconds | `zeroconf`, from `pip install "testerkit[lxi]"` |

A plain `pip install testerkit` leaves out the packages in the last column.

The LXI and serial backends print VISA addresses, such as `TCPIP::192.168.1.101::INSTR` and `ASRL/dev/ttyUSB0::INSTR` (`ASRL3::INSTR` for `COM3`), so you can write them in the station file for a driver that uses VISA. A driver that opens a serial port itself needs the [port's own name](addresses.md#resource-name). The LXI backend lists IPv4 addresses only.

`--protocol` names a backend too, such as `--protocol visa`, and can be repeated. A name that no backend has is refused, with the list of names.

## Identification

For VISA, the scan sends `*IDN?`, the standard question for an instrument's identity, and waits up to 2 seconds. `could not identify` means that the address is in the list, but no answer came, or one without a maker and model. The instrument may use another protocol, or be in use by another program. You can still write its address in the station file.

For a serial port, the scan sends nothing, so it shows `could not identify`: a port or its USB adapter doesn't say which instrument is behind it. The VISA backend sends `*IDN?` to the serial ports that the VISA library lists.

To list the addresses without sending `*IDN?`:

```bash
testerkit discover --visa --no-identify
```

## Empty result

With no VISA library, the scan says so:

```text
VISA: No VISA library is installed. Fix: install your instrument maker's VISA library (for example NI-VISA or Keysight IO Libraries Suite), or run `pip install pyvisa-py`.
```

PyVISA's [installation page](https://pyvisa.readthedocs.io/en/latest/introduction/getting.html) has the details.

A backend whose package is missing says so, with the command that installs it:

```text
LXI: Not searched. Protocol 'lxi' requires zeroconf. Install with: pip install zeroconf
```

`pyvisa-py` also needs `zeroconf`, to find network instruments that use HiSLIP. Without it the VISA backend lists the others and adds:

```text
VISA: Network instruments that use HiSLIP were not searched for: pyvisa-py needs the package zeroconf. Install with: pip install zeroconf
```

`No instruments found` means that a backend searched and listed nothing. That also happens when the search fails, and the scan doesn't say so. For VISA, check the power, the cable and the network, and look for the instrument in the VISA library's own tool.

`testerkit station setup` prints the same lines. `testerkit discover --json` writes these lines to standard error, and standard output holds the results alone. The HTTP API and the MCP tool give them under `problems`, by backend name, with `searched` `false` when the backend did not search.

If you know an instrument's address, you don't need the scan. Write the address in the station file, then connect with [`testerkit station check`](set-up-a-station.md#station-check).

## Related pages

- [Set up a station](set-up-a-station.md): turn the scan into files.
- [Addresses](addresses.md): the forms an address can have.
- [Quickstart](../get-started/quickstart.md): start without any instrument.
