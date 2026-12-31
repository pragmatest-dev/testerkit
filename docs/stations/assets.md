# Assets

An asset is a file about one physical item, such as the power supply with serial number `SIM-PSU-001`. A [definition](../configuration/definitions-and-assets.md) describes a design, for example a model of supply. The asset holds what is true of one item only, for example when its calibration is due.

You need one to record an instrument's calibration, and for a second bench of the same design. A single bench runs without any.

## Asset

Assets are YAML files in the project's `assets/` folder. This one is from the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), whose instruments are [mocks](mocks.md), objects that take the place of the drivers and return preset values:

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

`instrument` names the [instrument definition](instrument-definitions.md), `instruments/generic_psu.yaml`. `serial_number` is required. The `cal_` settings are the [calibration](calibration.md), and `location` is free text.

The definition and the serial number together identify the item, so two files can't have the same pair. The file name is free. Put a serial number made of digits in quotes, because YAML would read `0123` as a number.

`testerkit asset list` prints all assets, and `testerkit asset show SIM-PSU-001` prints one:

```text
Asset: generic_psu_SIM-PSU-001
----------------------------------------
Instrument: generic_psu
Serial: SIM-PSU-001
Location: Bay 3

Calibration:
  Due date: 2030-01-01 (1102 days remaining)
  Last cal: 2026-01-01
  Certificate: CAL-PSU-2026-001
  Lab: In-house
```

## Asset kinds

The first setting says what the item is. Each file has exactly one of these:

| Setting | The item | What else the file can hold |
|---|---|---|
| `instrument` | one instrument | calibration |
| `station` | one bench | `hostname`, the computer's name; address and serial number of its instruments |
| `fixture` | one [test fixture](../fixtures/fixtures.md), the hardware between the unit and the instruments | calibration; address of the unit under test; address and serial number of built-in instruments |

All three can have a `location`. A setting that belongs to the design is refused, and the message says where it goes. This is an address in an instrument asset, with the path shortened:

```text
assets/psu.yaml: resource_name: `resource_name` is not a field of an instrument asset
  Fix: it belongs to the station role (or a fixture asset's own resource_name)
```

An instrument's address depends on the bench it is on, so it is in the station file or the station's asset. `testerkit validate` finds such mistakes. A run on a station doesn't start while any asset file has one, even if it doesn't use that asset.

## Asset lookup

**An instrument's asset is found by definition and serial number, never by role.** When a run connects the instrument, TesterKit takes the serial number it reports. If it reports none, the role's `serial_number` from the station file or the station's asset is used. The asset can also name a definition that the role's definition [builds on](../configuration/base-definitions.md).

So you can move a supply to another role or bench that uses the same definition, and its calibration goes with it. The serial number has to be written exactly as reported, including upper and lower case.

No asset is found if the role has no `definition`, or if no serial number is known. The run then [warns that there is no calibration record](calibration.md#warning).

**A station's asset is found by the computer's name**, its `hostname`, or by `--station-serial-number`.

**A fixture's asset is found by the serial number** you give with `--fixture-serial-number` or that the fixture reports itself. A serial number without an asset is saved as you gave it.

## Station copies

A copy is one of several benches built to the same station file. Each has an asset:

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

For a test run or a [bench session](../runs/bench-sessions.md) on this bench, these values replace those in `stations/bench_01.yaml`. Per role, the asset can change the address and the serial number. It can't add a role or change a driver, so that the same tests run on every bench of the design.

**Give the address of every role.** Each role with a `resource_name` in the station file needs one in the asset, also when it is the same on both benches, such as an alias. When one is missing, a run or `testerkit.connect()` stops before any instrument is connected, also with mocked instruments, so that it can't control the first bench's instrument. `testerkit station check` and `testerkit validate` report it too, here with the path shortened:

```text
assets/bench_01_BENCH-0002.yaml: no address for `psu`; the one in stations/bench_01.yaml belongs to the first bench
  Fix: add `resource_name:` for `psu` under `instruments:`. If both benches use the same entry, such as an alias, repeat it here
```

An asset with the same `hostname` as the station file describes that very bench, so it doesn't have to repeat the addresses. If either file has no `hostname`, it needs them.

A bench that differs in more than this, such as one with another model of multimeter, is another design. It gets its own station file, which can [build on this one](../configuration/base-definitions.md).

## Related pages

- [Calibration](calibration.md): what a run does with the dates.
- [Definitions and assets](../configuration/definitions-and-assets.md): which facts go in which file.
- [Identity checks](identity-checks.md): what happens when another instrument answers.
- [Fixtures](../fixtures/fixtures.md): the hardware between the unit and the instruments.
- [Asset file](../reference/asset-file.md): every setting.
