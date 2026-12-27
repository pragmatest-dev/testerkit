# Parts

A part is a product you test, such as a 3.3 V buck converter, described in one YAML file in the folder `parts/`. The file lists the product's pins and the values it is specified by.

A run uses the part number and revision of the unit to find this file, so the limits come from the specification of the product on the bench. Judged with another revision's values, a unit can pass wrongly. Without a part file, tests run too: you then write the numbers in each [limit](../limits/limits.md).

## Part

This is the part of the [`05-part-spec` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec), shortened and with an accuracy added:

```yaml
# parts/buck_3v3.yaml
part_number: DEMO-BUCK-3V3
name: Demo 3.3 V Buck Converter
revision: A
description: 5 V to 3.3 V buck converter, 500 mA max.
pins:
  TP_VOUT: {designator: TP2, net: VOUT_3V3, type: signal}
characteristics:
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - nominal: 3.3
        accuracy: {pct_reading: 2}
```

- `part_number` and `revision` are what is printed on the unit or its label.
- `name` and `description` are for people.
- `pins` lists the points that are measured or driven. See [Pins](pins.md).
- `characteristics` lists the specified values, here an output of 3.3 V ± 2 %. See [Characteristics](characteristics.md).

The file name without `.yaml`, here `buck_3v3`, is what other files in the project use to refer to the part. If you leave out `part_number`, it is the file name.

An unknown setting is an error:

```text
parts/buck_3v3.yaml: rev: Extra inputs are not permitted
```

Messages on this page show the path shortened.

## Part and unit

A part is the design. A unit is one physical board built to it, with its own serial number. The part file describes what all units share, so it holds no serial number and no readings.

Each run saves the part number and revision with the unit's serial number. [Unit identity](../runs/unit-identity.md) shows where these come from.

## Uses

| TesterKit uses the part to | Described in |
|---|---|
| calculate limits from the specified values | [Spec limits](../limits/spec-limits.md) |
| find the wire that leads to a specified pin, and save the pin with the reading | [Pins](pins.md) |
| check that a fixture's connections name pins the part has | [Connections](../fixtures/connections.md) |
| find the stations whose instruments can test it | [Matching](../stations/matching.md) |
| talk to the unit and compare what it reports | [UUT drivers](uut-drivers.md) |

You can fill in the file for one of these uses and leave out the rest.

## Part selection

A run has at most one part, and it is chosen before the first test:

1. If you give a part number, the file with that number is used. Upper and lower case are the same.
2. If you give none and `parts/` has one file, that file is used.
3. If it has several, the run is refused in the [phase](../profiles/phases.md) `development`. In any other phase you are asked for the number.

**With one file, a different product on the bench is judged by it too,** unless you give the number or the unit reports it.

```bash
pytest --uut-part-number DEMO-BUCK-3V3 --uut-revision A
```

The start of the output names the file and the reason:

```text
part:  buck_3v3   (--uut-part-number)
```

A number that no file has stops the run:

```text
ERROR: --uut-part-number: no part definition has part number 'OTHER' (found: DEMO-BUCK-3V3)
  Fix: name a part number one of the parts/ files carries
```

**Without any part file, the number isn't checked.** It is saved as you typed it.

With a [UUT driver](uut-drivers.md), the unit can report its own part number. It is compared with the chosen part.

## Revisions

Write a file for each revision whose values differ, with the same `part_number`. A file can take over the rest from another one with [`base`](../configuration/base-definitions.md):

```yaml
# parts/buck_3v3_b.yaml
base: buck_3v3
revision: B
characteristics:
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - nominal: 3.35
        accuracy: {pct_reading: 2}
```

The entry `rail_3v3` replaces the one in `buck_3v3` as a whole, so state all of its settings. The other characteristics and the pins remain.

A part number alone is then not enough. In `development` the run is refused; in any other phase you are asked for the revision:

```text
ERROR: parts/buck_3v3.yaml: --uut-revision: part number 'DEMO-BUCK-3V3' has several revisions: buck_3v3.yaml (revision A), buck_3v3_b.yaml (revision B)
  Fix: pass --uut-revision <rev> to choose one
```

A file with a `revision` is used for that revision only. **A file without one is used for every revision that has no file of its own.** Two files with the same part number and revision are an error, which `testerkit validate` also finds.

A revision that no file serves stops the run:

```text
ERROR: parts/buck_3v3.yaml: --uut-revision: part number 'DEMO-BUCK-3V3' has no revision 'C' (revisions found: A, B)
  Fix: pass one of the revisions found as --uut-revision, or add a part file with `revision: C`
```

[Several products on one bench](../runs/several-products.md) shows this with fixtures and profiles.

## Related pages

- [Describe a part](describe-a-part.md): write the file from a datasheet.
- [Characteristics](characteristics.md): the specified values and their conditions.
- [Signal groups](signal-groups.md): pins that form a bus.
- [Part file](../reference/part-file.md): every setting.
