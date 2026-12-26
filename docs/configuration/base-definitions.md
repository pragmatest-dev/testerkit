# Base definitions

A base definition is a [definition](definitions-and-assets.md#definition) that another definition builds on, such as a model of multimeter that starts from a generic one. The new file names it with `base:` and states only what differs.

Without `base:`, two similar designs are two complete files, and a change to what they share has to be made in both. You don't need it for a second bench of the same design: that is an [asset](definitions-and-assets.md#second-bench).

## Base setting

The [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles) describes its multimeter in this file:

```yaml
# instruments/bench_dmm.yaml
base: generic_dmm
model: Bench DMM
name: Bench Digital Multimeter
```

`generic_dmm` is the file `instruments/generic_dmm.yaml`, without `.yaml`. It lists the multimeter's channels and what it can measure. `bench_dmm` inherits all of that and replaces `model` and `name`.

You can use `base:` in [stations](../stations/stations.md), [fixtures](../fixtures/fixtures.md), [instrument definitions](../stations/instrument-definitions.md) and [parts](../parts/parts.md). The base is a file of the same kind. It can have a `base:` of its own, but a chain that leads back to its start is an error.

Sequences, profiles and assets have no `base:`.

## Merge rule

A setting that the new file states replaces the inherited one. That includes a list: a definition that states one entry under `capabilities`, what the instrument can measure or supply, loses all the inherited entries.

Settings whose entries have names are merged by name instead:

| Kind | Merged by name |
|---|---|
| Station | `instruments` |
| Fixture | `connections`, `instruments` |
| Instrument definition | `channels`, `attributes` |
| Part | `pins`, `signal_groups`, `characteristics` |

An entry with a new name is added. An entry with an inherited name replaces that entry whole. This station has two [roles](../stations/roles.md), the names tests use for its instruments, each with the instrument's address as `resource_name`:

```yaml
# stations/bench_01.yaml
name: Bench 01
location: Bay 3
instruments:
  psu:
    type: psu
    driver: drivers.PSU
    resource_name: TCPIP::192.168.1.101::INSTR
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
    definition: bench_dmm
```

A bench of another design, with an electronic load added, builds on it. `drivers.ELoad` is a Python class of your own, like the other drivers:

```yaml
# stations/bench_load.yaml
base: bench_01
name: Load bench
location: Bay 4
instruments:
  psu:
    type: psu
    driver: drivers.PSU
    resource_name: TCPIP::192.168.1.201::INSTR
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.202::INSTR
    definition: bench_dmm
  load:
    type: electronic_load
    driver: drivers.ELoad
    resource_name: TCPIP::192.168.1.203::INSTR
```

`bench_load` has the roles `psu`, `dmm` and `load`. Without its `definition` line, `dmm` would have none, because the entry is replaced whole.

**An inherited role keeps the first bench's address.** State every instrument that the new bench has itself, or a run there can control the instrument on the first bench. A misspelled name, such as `dnm` for `dmm`, adds a role and leaves the inherited one in place. `testerkit station show bench_load` prints the [result](#merged-definition).

With only the address, the entry is incomplete:

```yaml
# stations/bench_load.yaml (invalid)
base: bench_01
instruments:
  dmm:
    resource_name: TCPIP::192.168.1.202::INSTR
```

```text
stations/bench_load.yaml: instruments.dmm.type: a role needs `type`, or a `definition` that gives one
  Fix: add `type:` to the 'dmm' role, or name an existing instrument definition in `definition:`
```

## Entry removal

`null` removes an inherited entry. With this line in place of its `psu` entry, `bench_load` has no `psu`:

```yaml
# stations/bench_load.yaml (under instruments:)
psu: null
```

Removing a name that the base doesn't have is an error:

```text
stations/bench_load.yaml: instruments.scope: `scope: null` removes an entry but the base has no 'scope'
  Fix: delete the `scope: null` line, or name an entry the base has
```

`null` also clears an optional single setting, such as `location: null`.

## Templates

TesterKit comes with generic instrument definitions, such as `generic_dmm` and `generic_psu`. They are templates to copy: `base:` finds only files in your own project. This command copies one into `instruments/`:

```bash
testerkit instrument new --from generic_dmm
```

If the file isn't there, a definition that builds on it stops with `Base instrument definition 'generic_dmm' not found`.

A station can also exist only as a base, and then a run can't use it. That is a station that others build on, and that nothing ties to one bench: it has no `hostname`, `location`, address or serial number, and no asset names it.

## Merged definition

`show` prints the merged definition, and first the files it comes from. This is the start of the output for `bench_dmm`, without the line that names the project folder:

```bash
testerkit instrument show bench_dmm
```

```text
instrument: bench_dmm
# bench_dmm (instruments/bench_dmm.yaml), built on generic_dmm (instruments/generic_dmm.yaml)
manufacturer: "Generic"
model: "Bench DMM"
name: "Bench Digital Multimeter"
description: "General-purpose DMM for DC/AC voltage, current, and resistance measurement"
type: "dmm"
```

`testerkit instrument list` marks a definition that others build on:

```text
bench_dmm  dmm  Bench Digital Multimeter
bench_psu  psu  Bench DC Power Supply
generic_dmm (base of bench_dmm)  dmm  Generic Digital Multimeter
generic_psu (base of bench_psu)  psu  Generic DC Power Supply
```

`testerkit station`, `fixture` and `part` have the same two commands.

## Related pages

- [Stations](../stations/stations.md): what a station file describes.
- [Instrument definitions](../stations/instrument-definitions.md): what a definition of an instrument holds.
- [Setting precedence](setting-precedence.md): which value applies when a test's setting is stated in several places.
