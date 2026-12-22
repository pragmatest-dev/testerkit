# Stations

A station file describes one test bench: which instruments it has, what each one does, and where it's connected.

Without it, addresses end up inside the tests, and a second bench needs its own copy of the code. With it, the same tests run on any bench that has the right instruments.

You bring the **drivers**, the Python classes that talk to your instruments. The station file says which one to use.

## Describe a bench

```yaml
# stations/bench_1.yaml
name: "Bench 1"
location: "Lab A"

instruments:
  psu:
    definition: tutorial_psu
    resource_name: "TCPIP::192.168.1.101::INSTR"
  dmm:
    definition: tutorial_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

`psu` and `dmm` are **roles**: the job an instrument does here. A test asks for `dmm` and gets whatever this bench uses for that job. If the meter is swapped for another model, you change this file and no tests.

The `definition` points at a file that says what the instrument is and which driver to load:

```yaml
# instruments/tutorial_dmm.yaml
manufacturer: Tutorial
model: "DMM-1"
type: dmm
driver: drivers.bench.DMM
```

The `resource_name` is passed to the driver when TesterKit connects:

| Connection | Example |
|---|---|
| Network | `TCPIP::192.168.1.100::INSTR` |
| USB | `USB0::0x2A8D::0x0101::MY12345::INSTR` |
| GPIB | `GPIB0::5::INSTR` |
| Serial port | `ASRL/dev/ttyUSB0::INSTR`, or `ASRLCOM3::INSTR` on Windows |

## Let TesterKit write it

You don't have to look addresses up. `testerkit station setup` scans the bench, asks what each instrument is for, and lists the changes before it writes anything:

```bash
testerkit station setup
```

It doesn't know your driver, so add the `driver` line to each new file in `instruments/` yourself.

## Choose the station

With one station file, there's nothing to choose. With more, TesterKit takes the first of these that applies:

1. The one you name: `pytest --station bench_2`
2. The one whose `hostname` is this computer's name
3. The `default_station` in `testerkit.yaml`

If none applies, the run stops and lists the stations it found.

Put `hostname` in each station file and nobody has to remember the flag. The start of a run says which station it used and why, unless you use `pytest -q`:

```text
station:  bench_2   (--station)
```

## Add a bench that's nearly the same

Copying a station file means fixing every mistake twice. If one bench has an extra supply, build on the first one and write only the difference:

```yaml
# stations/bench_hv.yaml
name: "High-voltage bench"
base: bench_1
hostname: bench-pc-02

instruments:
  hv_psu:
    definition: tutorial_psu
    resource_name: "TCPIP::192.168.1.120::INSTR"
```

`testerkit station show bench_hv` prints the result with everything filled in.

> **Give it its own `hostname`.** Otherwise it takes over the one in `bench_1`, and that bench's own computer runs as `bench_hv`.

A role you write again replaces the whole role, not one line of it.

## Good to know

- **The instruments your tests ask for connect before the first step.** If one doesn't answer, no step runs, and neither does cleanup.
- **Don't define `dmm` in `conftest.py` as well.** Your tests would read from that one, while the run saves the station's meter as the one that was used.
- **To check the instruments themselves,** see [Serial numbers and calibration](serial-numbers-and-calibration.md).
- **To run without a bench,** see [Mock instruments](mock-instruments.md).
