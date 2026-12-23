# Stations

A station file describes one test bench: which instruments it has, what each one does, and where it's connected.

Without it, addresses end up inside the tests, and a second bench needs its own copy of the code. With it, the same tests run on any bench that has the right instruments.

You bring the **drivers**, the Python classes that talk to your instruments. The station file says which one to use. If you're still on one bench with the driver created in `conftest.py`, you don't need a station file yet.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), 2026-12-23, with simulated instruments. Outputs are trimmed to the lines that matter. WAITS: fixes branch, for `testerkit station check` with a driver in the project's own `drivers/` folder.

## Describe a bench

```yaml
# stations/bench_1.yaml
name: "Bench 1"
hostname: bench-pc-01
location: "Lab A"

instruments:
  psu:
    definition: tutorial_psu
    resource_name: "TCPIP::192.168.1.101::INSTR"
  dmm:
    definition: tutorial_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

`psu` and `dmm` are **roles**: the job an instrument does here. A test asks for `dmm` and gets whatever this bench uses for that job.

The `definition` points at a file that says what the instrument is and which driver to load:

```yaml
# instruments/tutorial_dmm.yaml
manufacturer: Tutorial
model: "DMM-1"
type: dmm
driver: drivers.bench.DMM
```

One question leads to the next, and each has its own file:

```text
def test_output_voltage(dmm, ...)     what the test needs
  -> stations/bench_1.yaml            where it is on this bench
  -> instruments/tutorial_dmm.yaml    what it is
  -> drivers/bench.py                 how to talk to it
```

The `resource_name` is the instrument's address, passed to the driver when TesterKit connects. [Find and address instruments](find-and-address-instruments.md) shows how to get it, and [Instrument drivers](instrument-drivers.md) how to write the class.

## Let TesterKit write it

You don't have to look addresses up. `testerkit station setup` scans the bench, asks what each instrument is for, and lists the changes before it writes anything:

```bash
testerkit station setup
```

It doesn't know your driver, so add the `driver` line to each new file in `instruments/` yourself. [A whole session](find-and-address-instruments.md#let-station-setup-write-the-addresses) is on the next page.

## Choose the station

With more than one station file, TesterKit takes the first of these that applies:

1. The one you name: `pytest --station bench_2`
2. The one whose `hostname` is this computer's name
3. The `default_station` in `testerkit.yaml`

If none applies, the run stops:

```text
ERROR: station: 2 station definitions found (bench_1, bench_2) and nothing selects one
  Fix: pass --station <id>, or set default_station in testerkit.yaml
```

[How each file is picked](../run-and-operate/run-tests.md#how-each-file-is-picked) has the full order, for the other files too.

Put `hostname` in each station file and nobody has to remember the flag. The start of a run says which station it used and why, unless you use `pytest -q`:

```text
station:  bench_2   (--station)
```

> **The only station file is used on any computer,** even if its `hostname` names a different one. Copy the project to a second PC and its results are saved under the first bench's name, until you add a station file for it.

## Add a bench that's nearly the same

Copying a station file means fixing every mistake twice. Say the second bench has another make of meter. Build on the first file with `base`, and write only the difference:

```yaml
# stations/bench_2.yaml
name: "Bench 2"
base: bench_1
hostname: bench-pc-02

instruments:
  dmm:
    definition: other_dmm
    resource_name: "TCPIP::192.168.1.200::INSTR"
```

`testerkit station show bench_2` prints the result with everything filled in.

**Write the whole role again,** even to change one line. A role in this file replaces the one from `bench_1`. With only a `resource_name`, TesterKit no longer knows what the instrument is and refuses the file:

```text
ERROR: stations/bench_2.yaml: instruments.dmm.type: a role needs `type`, or a `definition` that gives one
```

**Give it its own `hostname`.** Otherwise it takes over the one in `bench_1`, and that bench's own computer runs as `bench_2`.

## Give both meters the same methods

The tests stay as they are only if the new driver answers to the same method names. This one calls its method `read_volts_dc`, and `testerkit validate` finds nothing wrong with the files:

```text
tests/test_rail.py::test_output_voltage FAILED                           [100%]
E   AttributeError: 'OtherDMM' object has no attribute 'measure_dc_voltage'
```

Fix it in the driver, not in the tests. Add the name your tests use:

```python
# drivers/other.py (inside class OtherDMM)
    def measure_dc_voltage(self) -> float:
        return self.read_volts_dc()
```

## Record a second, identical bench

Two benches built to the same drawing are one design and two copies. Don't write a second station file. Record the copy as an **asset**, with only what differs:

```yaml
# assets/bench_1_copy.yaml
station: bench_1
serial_number: "BENCH-0002"
hostname: bench-pc-03

instruments:
  psu:
    resource_name: "TCPIP::192.168.1.151::INSTR"
  dmm:
    resource_name: "TCPIP::192.168.1.150::INSTR"
```

The PC named `bench-pc-03` picks this copy, and the run says so:

```text
station:  bench_1   (hostname bench-pc-03, asset bench_1_copy)
```

To name it yourself, use `pytest --station-serial BENCH-0002`. A copy can change addresses, serial numbers and the location. It can't add an instrument or use another model.

## Good to know

- **Instruments connect before the first step.** A meter that's switched off should stop the run at the start, not three hours in. If one doesn't answer, no step runs, and neither does cleanup.
- **An instrument no test asks for isn't connected.** A broken load doesn't stop a voltage check.
- **`fixture 'scope' not found` usually means this bench has no `scope`.** pytest calls it a fixture because every role becomes a [pytest fixture](../get-started/the-pytest-you-need.md). Look in the station file.
- **Don't define `dmm` in `conftest.py` as well.** An instrument has one home, and with a station that is the station file.
- **A file with no `hostname`, `location`, address or serial number, that another file uses as its `base`, isn't a station.** It's a design with no bench behind it. It's never picked, and naming it is an error.
- **The time zone decides which day a run counts in.** TesterKit uses the PC's own. Set `timezone: America/Denver` only when the PC's clock is on another zone. If you copy a file from another site, remove that line, or runs land on the wrong day.
- **Making a disk image of a PC?** First [delete its machine id](../run-and-operate/set-up-a-station-pc.md#copy-a-pc), or every PC made from it counts as one machine.
- **To check the instruments themselves,** see [Serial numbers and calibration](serial-numbers-and-calibration.md).
- **To run without a bench,** see [Mock instruments](../build-tests/mock-instruments.md).

Every key is in the [configuration reference](../reference/configuration.md).

WAITS: Y226. The same name in both places will be an error in the test list, in `testerkit validate` and in pytest, and a warning when you save the station. Today your tests read from the one in `conftest.py`, while the run saves the station's meter.
