# Stations

A station is a test bench: a computer and the instruments it controls, such as a power supply and a multimeter. A YAML file in the project's `stations/` folder describes it.

The file holds what belongs to the bench, such as the address of each instrument. Tests ask for an instrument by its name in the file, so the same tests run on another bench, or after an address changes. You don't need a station for tests that define their instruments [in their own code](../tests/tests.md#arguments).

## Station file

This is part of the station file of the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments):

```yaml
# stations/bench_01.yaml
name: Bench 01
description: Minimal bench — PSU sources the rail input, DMM measures the rail.
instruments:
  psu:
    type: psu
    driver: drivers.PSU
    resource_name: TCPIP::192.168.1.101::INSTR
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
```

The example replaces its instruments with [mocks](mocks.md), objects that return preset values, with `mock_instruments: true` in `testerkit.yaml`, so `pytest` in the example's main folder contacts none of these addresses. In your own file, replace every address.

The file's name without `.yaml`, `bench_01`, is the station's id, which commands use. `name` is a label for people; without it, the label is the id. `psu` and `dmm` are [roles](roles.md), the names tests use for the [instruments](instruments.md). `driver` is the Python class that talks to the instrument, and `resource_name` is its [address](addresses.md).

These optional settings describe the bench itself:

| Setting | What it is |
|---|---|
| `hostname` | the computer's name on the network, which selects the station |
| `location` | where the bench is, as free text |
| `timezone` | the bench's time zone, such as `America/Denver`; without it, the computer's |

Set `timezone` when the computer's clock runs on another zone, such as UTC. It must be a name from the [IANA list](https://docs.python.org/3/library/zoneinfo.html).

The [reference](../reference/station-file.md) lists every setting.

## Station selection

A run uses one station. The first of these that applies chooses it:

1. `--station-definition bench_01` or `--station-serial-number BENCH-0002` on the command line
2. the computer's name, when a station file or a [station asset](#second-bench) has it as `hostname`
3. `default_station` in `testerkit.yaml`
4. the only station file, not counting [a base without bench details](../configuration/base-definitions.md)

The start of the run shows the station and the reason. In the example it is:

```text
station:  bench_01   (default_station)
```

With `hostname`, each bench finds its own station, and all benches can share the same project files. Upper and lower case don't matter. Two station files with the same `hostname` stop the start, unless you name the station.

When there are several and nothing chooses, the run doesn't start, so that adding a file can't silently change the bench:

```text
ERROR: station: 2 station definitions found (bench_01, bench_02) and nothing selects one
  Fix: pass --station-definition <id>, or set default_station in testerkit.yaml
```

**A chosen station isn't always the bench you sit at.** On a computer that no file names, rules 3 and 4 still choose a station, and the run connects to that station's addresses. Give every bench a `hostname` before you run a test that turns on an output.

Without any station file, a run has no station and uses the instruments your own code defines.

## Second bench

A second bench built the same way, with the same roles, drivers and models, is the same design. It gets an [asset](../configuration/definitions-and-assets.md#second-bench), a file for one physical item, and no second station file. The asset gives the address of every instrument. [Station copies](assets.md#station-copies) shows one.

On that bench's computer, the start names the asset too:

```text
station:  bench_01   (hostname bench-pc-2, asset bench_01_BENCH-0002)
```

## Station in results

Each run saves the station's id, name and location, and the computer's name. The computer's name is its own, whatever `hostname` says, and is saved without a station too. The serial number comes from the asset, so a bench without one has none. If the asset has a `location`, that one is saved.

The run also saves the time zone and its difference to UTC. A changed `timezone` applies to later runs only.

`testerkit runs`, `testerkit show`, the HTML and PDF reports and the operator UI show the station's name with its serial number, such as `Bench 01 · BENCH-0002`. Without a name they show its id, and without a station they leave it empty. The computer's name is shown separately, as the hostname. The metrics and the **Measurements** screen count by the hostname and the station's id, so two station files on one computer are counted apart. `testerkit runs --json` has each value on its own.

## Related pages

- [Set up a station](set-up-a-station.md): write the file from a scan of the bench.
- [Instruments](instruments.md): the entries under `instruments`.
- [Assets](assets.md): how a run finds the file of a second bench.
- [Run selection](../runs/run-selection.md): how a run chooses its other files.
- [Base definitions](../configuration/base-definitions.md): a station built on another.
