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

NI: No instruments found

LXI: No instruments found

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
| NI | `--ni` | devices known to NI System Configuration | `nisyscfg`, and NI's software |
| LXI | `--lxi` | network instruments that announce themselves within 3 seconds | `zeroconf`, from `pip install "testerkit[lxi]"` |

A plain `pip install testerkit` leaves out the packages in the last column.

**An LXI address is not a VISA address.** The scan prints it as `LXI::192.168.1.101:80`. For a driver that uses VISA, write `TCPIP0::192.168.1.101::inst0::INSTR`, the form the VISA scan prints.

## Identification

For VISA, the scan sends `*IDN?`, the standard question for an instrument's identity, and waits up to 2 seconds. `could not identify` means that the address is in the list, but no answer came, or one without a maker and model. The instrument may use another protocol, or be in use by another program. You can still write its address in the station file.

For a serial port, the scan reads the USB adapter's maker and model and sends nothing. The instrument behind the adapter stays unknown.

To list the addresses without sending `*IDN?`:

```bash
testerkit discover --visa --no-identify
```

## Empty result

`No instruments found` also appears when a package is missing or a backend fails. The scan doesn't say which. For VISA, ask PyVISA, which is installed with TesterKit:

```bash
python -c "import pyvisa; print(pyvisa.ResourceManager().list_resources())"
```

- **`Could not locate a VISA implementation`:** no VISA library is installed. Install your instrument maker's, or `pyvisa-py` with `pip install pyvisa-py`. PyVISA's [installation page](https://pyvisa.readthedocs.io/en/latest/introduction/getting.html) has the details.
- **An empty list, `()`:** the library works and lists nothing. Check the power, the cable and the network, and look for the instrument in the VISA library's own tool.
- **Addresses:** the library sees them. Run the scan again.

For the other backends, install the package from the table first.

If you know an instrument's address, you don't need the scan. Write the address in the station file, then connect with [`testerkit station check`](set-up-a-station.md#station-check).

## Related pages

- [Set up a station](set-up-a-station.md): turn the scan into files.
- [Addresses](addresses.md): the forms an address can have.
- [Quickstart](../get-started/quickstart.md): start without any instrument.
