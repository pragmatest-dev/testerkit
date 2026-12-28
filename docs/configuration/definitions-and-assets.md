# Definitions and assets

A definition is a file that describes a design, such as a model of power supply or the instruments a bench is built with. An asset is a file that describes one physical item, such as the power supply with serial number `SIM-PSU-001`. Both are YAML files in the [project](projects.md):

```text
instruments/generic_psu.yaml               a model: its channels, voltage and current ranges
assets/generic_psu_SIM-PSU-001.yaml        one supply: its serial number and calibration dates
```

A second bench built like the first adds one asset, which holds the address of each of its instruments and other facts about that bench. The asset can't add or remove an instrument or change its driver, so tests find the same instrument names on both benches.

You also need an asset to save a bench's serial number or an instrument's calibration, except a due date that its driver reports.

## Definition

A [station](../stations/stations.md) is a bench with its instruments. This is part of the station file of the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments):

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  psu:
    type: psu
    driver: drivers.PSU
    resource_name: TCPIP::192.168.1.101::INSTR
    definition: bench_psu
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
    # its definition, bench_dmm, is left out here
```

`psu` (power supply) and `dmm` (multimeter) are [roles](../stations/roles.md), the names tests use for the instruments. `type` is the kind of instrument. `driver` names the Python class that talks to it, from `drivers/`. `resource_name` is its address, a fact about one bench. A station file can hold such facts, so a [single bench](#single-bench) needs no asset.

`definition` names the file that describes the model:

```yaml
# instruments/bench_psu.yaml
base: generic_psu
model: Bench PSU
name: Bench DC Power Supply
```

It takes the channels and ranges from `generic_psu.yaml`.

## Asset

The example has one asset:

```yaml
# assets/generic_psu_SIM-PSU-001.yaml
instrument: generic_psu
serial_number: SIM-PSU-001
cal_due: 2030-01-01
cal_last: 2026-01-01
cal_certificate: CAL-PSU-2026-001
cal_lab: In-house
location: Bay 3
```

`instrument` names the definition. The asset also applies to `bench_psu`, which builds on `generic_psu`. A role without a `definition` gets no asset.

When a run connects a supply that reports this serial number, TesterKit finds the asset and saves the calibration with the run. A due date that the driver itself reports is saved instead of the asset's. After the asset's due date, the run [warns or stops](../stations/calibration.md). The example's runs save no calibration, because its instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values.

Every asset needs a serial number. For an instrument, write exactly what it reports. If it reports none, choose any text, and set it as the role's `serial_number` in the station file or the station's asset. Put digits in quotes, or YAML reads a number. The file name is free.

## File kinds

| Kind | Definition | One physical item |
|---|---|---|
| [Instrument](../stations/instrument-definitions.md) | `instruments/`: a model, and what it can measure or supply | asset: serial number, calibration |
| [Station](../stations/stations.md) | `stations/`: the roles, with their drivers | asset: serial number, computer name, location, addresses of its instruments |
| [Fixture](../fixtures/fixtures.md) | `fixtures/`: the wiring between the product and the instruments | asset: serial number, calibration, address of the unit under test |
| [Part](../parts/parts.md) | `parts/`: a product, with its pins and specification | no file |

The physical item of a part is the unit under test (UUT). Its [serial number](../runs/unit-identity.md) is saved with the run.

## Single bench

A station file can also hold the bench's location and the computer's name, as `hostname`, but not the bench's serial number.

## Second bench

A second bench with the same roles, drivers and instrument models is an asset. This one isn't in the example:

```yaml
# assets/bench_01_BENCH-0002.yaml
station: bench_01
serial_number: BENCH-0002
hostname: bench-pc-2
location: Lab, table 2
instruments:
  psu:
    resource_name: TCPIP::192.168.1.201::INSTR
  dmm:
    resource_name: TCPIP::192.168.1.202::INSTR
```

On the computer named `bench-pc-2`, a run uses these addresses, unless you [name another station](../runs/run-selection.md), and saves `BENCH-0002` as the station's serial number.

**Give every address.** Each role with a `resource_name` in the station file needs one in the asset too, even when it is the same, or the run stops before any instrument is connected. An asset with the station file's own `hostname` [doesn't need them](../stations/assets.md#station-copies). A computer that no file names still uses the station file's addresses when `bench_01` is the [default station](projects.md#defaults) or the only one, so a run there can control the first bench's instrument.

For each role, this asset can set only the address and the instrument's serial number. Anything else stops the run before the first test. An instrument that [clearly reports another model](../stations/identity-checks.md) than its definition names stops the run, at the latest when a test first uses it.

## Base definitions

A bench with an extra supply, or another model of multimeter, is a different design with its own station file. With `base: bench_01`, that file states only the differences. [`base:`](base-definitions.md) makes one design from another, never a second bench of the same design.

The new file also inherits the addresses, the location and any `hostname`, so give it its own. With an inherited `hostname`, the first bench's computer can run the new design. Write a changed instrument's entry in full.

## Related pages

- [Set up a station](../stations/set-up-a-station.md): write the files for a bench.
- [Assets](../stations/assets.md): how a run finds the asset of an instrument, a station or a fixture.
- [Calibration](../stations/calibration.md): what TesterKit does with the dates.
- [Asset file](../reference/asset-file.md): every setting of an asset.
