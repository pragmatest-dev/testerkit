# Find and address instruments

Every instrument needs an address, so your tests reach the right one. This page shows how to install what's needed to talk to it, find the address, and check that it answers.

You need it once per bench, and again when an instrument moves. If your bench has a finished [station file](stations.md) and the run connects, skip it.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), 2026-12-23. Not run again on `e48fa091`; the search for instruments hasn't changed since. No instrument was attached and no network was scanned. The two instruments are simulated on the same PC, and a small discovery plugin listed them. The outputs show `VISA` in place of the plugin's name, and example addresses in place of the simulated ones. USB, GPIB, NI and LXI were **not tried**. Everything about Windows is **not tested**.

## Install a VISA library

VISA is the common way to talk to bench instruments over network, USB, GPIB and serial. PyVISA comes with TesterKit, but it's only the Python half. It needs one of these below it:

| Library | Works with | Install |
|---|---|---|
| [NI-VISA](https://pyvisa.readthedocs.io/en/latest/faq/getting_nivisa.html) or Keysight IO Libraries | All four, and what a GPIB adapter's maker usually supports | From the vendor |
| [pyvisa-py](https://pyvisa.readthedocs.io/projects/pyvisa-py/en/latest/installation.html) | Network as it is. USB, GPIB and serial need more packages | `pip install pyvisa-py` |

If only network instruments are on your bench, `pyvisa-py` is enough. With both installed, PyVISA takes the vendor's. The vendor's library and your Python must both be 64-bit, or both 32-bit.

See what PyVISA found:

```bash
pyvisa-info
```

Without either, a run stops before the first step:

```text
instruments.dmm: instrument at TCPIP::192.168.1.100::INSTR could not connect: Could not
locate a VISA implementation. Install either the IVI binary or pyvisa-py.
```

The `Fix` line below it talks about address and cabling. Ignore it here: a library is missing.

## Scan the bench

```bash
testerkit discover
```

```text
Scanning for instruments...

VISA: Found 2 instrument(s)
------------------------------------------------------------
  Tutorial PSU-1 (SN: PSU001) (TCPIP::192.168.1.101::INSTR)
  Tutorial DMM-1 (SN: DMM001) (TCPIP::192.168.1.100::INSTR)
```

It scans every bus it can, asks each instrument `*IDN?`, and changes nothing. Narrow it down when it's slow, or when you may not scan the company network:

| Flag | Scans | Also needs |
|---|---|---|
| `--visa` | What the VISA library sees | A VISA library |
| `--serial` | Serial ports | `pip install pyserial` |
| `--ni` | National Instruments devices | `pip install "testerkit[ni]" nisyscfg` |
| `--lxi` | Instruments that announce themselves on the network | `pip install "testerkit[lxi]"` |

> **"No instruments found" may mean a missing library.** The scan doesn't say when it had nothing to scan with. Run `pyvisa-info` first.

A bus it doesn't know can be added with a discovery plugin.

## Let station setup write the addresses

`testerkit station setup` does the same scan, and asks what each instrument is for:

```text
Scanning for instruments...
  Tutorial PSU-1 (SN: PSU001) (TCPIP::192.168.1.101::INSTR)
  Tutorial DMM-1 (SN: DMM001) (TCPIP::192.168.1.100::INSTR)
Station id [bench_01]: bench_1
Tutorial PSU-1 (TCPIP::192.168.1.101::INSTR): role name (skip to leave it out) [tutorial_psu_1]: psu
Type of Tutorial PSU-1 [other]: psu
Tutorial PSU-1 (TCPIP::192.168.1.101::INSTR): calibration due (YYYY-MM-DD, blank to skip): 2027-12-01
Tutorial DMM-1 (TCPIP::192.168.1.100::INSTR): role name (skip to leave it out) [tutorial_dmm_1]: dmm
Type of Tutorial DMM-1 [other]: dmm
Tutorial DMM-1 (TCPIP::192.168.1.100::INSTR): calibration due (YYYY-MM-DD, blank to skip):

Changes:
  add role psu: type psu, definition tutorial_psu_1, resource_name TCPIP::192.168.1.101::INSTR
  add role dmm: type dmm, definition tutorial_dmm_1, resource_name TCPIP::192.168.1.100::INSTR
  write instruments/tutorial_psu_1.yaml
  write instruments/tutorial_dmm_1.yaml
  set assets/tutorial_psu_1_PSU001.yaml cal_due 2027-12-01
  set hostname bench-pc-01
Write these changes? [y/N]: y
Written. Check them with: testerkit validate
```

Nothing is written before you say yes. Then add a `driver` line to each new file in `instruments/`: a scan can't know [your driver](instrument-drivers.md). Run it again when you change the bench, and it lists only what's different.

> **Check the addresses it wrote for serial and LXI finds.** They come out as `/dev/ttyUSB0` and `LXI::...`, which aren't VISA addresses. If your driver uses VISA, rewrite them as in the next table. A serial port is also listed under the name of its USB adapter, not of the instrument behind it.

## Write an address by hand

| Connection | Example |
|---|---|
| Network | `TCPIP::192.168.1.100::INSTR` |
| Network, on a plain port | `TCPIP::192.168.1.100::5025::SOCKET` |
| USB | `USB0::0x2A8D::0x0101::MY12345::INSTR` |
| GPIB | `GPIB0::5::INSTR` |
| Serial | `ASRL/dev/ttyUSB0::INSTR`, or `ASRL3::INSTR` for COM3 on Windows |

The [PyVISA documentation](https://pyvisa.readthedocs.io/en/latest/introduction/names.html) has all the forms. They hold for drivers that use VISA. Another library has its own: NI's calls a card `Dev1`, and pySerial wants `/dev/ttyUSB0`.

A network address can change when the instrument restarts. Give the instrument a fixed address, or use its host name in place of the numbers.

## Check that it answers

```bash
testerkit station check bench_1
```

```text
station: bench_1 (--station)
  psu: reachable; identity reported; calibration none, no date
  dmm: reachable; identity reported; calibration none, no date
```

**Look for `identity reported`.** That means the instrument answered. With `reachable; identity none`, a connection was opened and nobody answered. A dead address can look like this too, and the command still succeeds.

If your driver is in the project's own `drivers/` folder, the check can't find it (`No module named 'drivers'`). On Linux, put the project folder on Python's path:

```bash
PYTHONPATH=. testerkit station check bench_1
```

## When it doesn't connect

| You see | Usually |
|---|---|
| `Could not locate a VISA implementation` | No VISA library, see above |
| `No package named pyvisa_py` | The instrument has no `driver`. TesterKit then opens it with `pyvisa-py`, even if NI-VISA is installed |
| `Connection refused` | Wrong address, or the instrument's remote control is off |
| `VI_ERROR_TMO ... Timeout expired` | Something is there and doesn't answer: another program holds it, or the driver's line ending is wrong. In `station check` this shows as a Python traceback |
| `is not the one the role declares` | The address belongs to another instrument |

To find out whether it's TesterKit or the bench, try the address without TesterKit:

```python
import pyvisa

meter = pyvisa.ResourceManager().open_resource("TCPIP::192.168.1.100::INSTR")
print(meter.query("*IDN?"))
```

If this fails as well, the problem is the address, the cable or the VISA library.

## Good to know

- **A `SOCKET` or serial address needs a driver.** The driver has to say how a line ends. Without one, TesterKit asks `*IDN?` before your test can set it, and the question times out.
- **A scan can miss an instrument.** Many network instruments don't announce themselves. Write their address by hand.
- **`--protocol` is only on `station setup`.** `testerkit station setup --protocol visa` is what `testerkit discover --visa` is for the scan. A misspelled name isn't reported: it finds nothing.

Every flag is in the [command reference](../reference/cli.md).

WAITS: a place in the reference for the section on writing a discovery plugin. Link to it when it has one.
