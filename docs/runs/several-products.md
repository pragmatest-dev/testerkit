# Several products on one bench

You set up one bench so that each product, and each revision of it, is tested with its own limits, sequence and fixture. A unit judged with another product's limits can pass wrongly. You need a [station](../stations/stations.md), the file that lists the bench's instruments, and for each product a [sequence](../sequences/sequences.md), the list of tests.

## Part per revision

A [part](../parts/parts.md) is the file that describes a product. Write one for each product, and one for each revision whose values differ. This power board has a 3.3 V output, which may be 2 % off (`pct_reading`):

```yaml
# parts/power_board_a.yaml
part_number: "PB-100"
revision: "A"
name: Power board
pins:
  VIN: {designator: J1, net: VIN}
  VOUT: {designator: TP1, net: VOUT}
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - nominal: 3.3
        accuracy: {pct_reading: 2}
```

`designator` is the connector or test point, and `net` the signal's name in the schematic.

Revision B has a 3.0 V output. Its file takes over what it doesn't state from the part file named in `base`, given without `.yaml`:

```yaml
# parts/power_board_b.yaml
base: power_board_a
revision: "B"
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - nominal: 3.0
        accuracy: {pct_reading: 2}
```

The sequence takes its limits [from the part](../limits/derive-limits.md), so both revisions share it.

**Give every part file a `revision`.** A file without one is used for any revision that has no file of its own.

## Profile per product

A [profile](../profiles/profiles.md) is a named set of settings for a run. Write one for each product, with the sequence and the [fixture](../fixtures/fixtures.md), the file that says how the unit is wired to the instruments:

```yaml
# profiles/power_board.yaml
description: Power board, all revisions
sequence: power_board
fixture: power_nest
stations: [bench_1]
```

`power_board` is your sequence, `sequences/power_board.yaml`, and `bench_1` your station.

The fixture lists the parts that fit in it, also by file name:

```yaml
# fixtures/power_nest.yaml
parts: [power_board_a, power_board_b]
connections:
  vin: {uut_pin: VIN, instrument_role: psu}
  vout: {uut_pin: VOUT, instrument_role: dmm}
```

A profile can't name the part, so you give both. Some lines are left out:

```text
$ pytest --test-profile=power_board --uut-part-number=PB-100 --uut-revision=B --uut-serial=PB-0001
profile:  power_board   (--test-profile)
station:  bench_1   (the only station definition)
part:  power_board_b   (--uut-part-number)
sequence:  power_board   (from profile power_board)
fixture:  power_nest   (profile)
```

`testerkit show` with the run's ID shows that revision B's limits were used:

```text
  output_voltage: 3.01 V [passed]  limit 2.94 to 3.06
```

## Checks

TesterKit checks that the files fit together before it connects an instrument. Here the part number is that of another product, a sensor board:

```text
ERROR: parts: part 'sensor_board' is not in the `parts:` list of fixture 'power_nest': ['power_board_a', 'power_board_b']
  Fix: add 'sensor_board' to the fixture's `parts:`, or choose another fixture
```

A sequence can list its parts too, with [the same key](../sequences/sequences.md#parts-a-sequence-is-for). It stops another product's sequence also where no fixture file does.

| Mistake | What happens |
|---|---|
| Part number or revision left out, with several to choose from | refused in the `development` [phase](../profiles/phases.md), or stage of testing; other phases ask, or refuse on a build server, where the variable `CI` is set |
| Part number or revision that no file has | refused |
| Part that isn't in the fixture's or the sequence's `parts` list | refused |
| Station that isn't in the profile's `stations` list | refused |
| Wrong revision that the fixture also accepts | **not noticed:** the unit is judged with that revision's limits |
| Another product's sequence, without a profile | **not noticed** if it lists no `parts` and its tests need no fixture |
| Wrong board on the bench | **not noticed,** unless the board reports what it is |

Without either profile option, `TESTERKIT_TEST_PROFILE` takes precedence over the project's `default_profile`. Use `--no-test-profile` to skip both. With no default profile or sequence, the test functions run without the limits in your sequences.

## Reported identity

TesterKit can compare your choice with what the board itself reports. Name its [UUT driver](../parts/uut-drivers.md), the Python class that talks to the unit under test, in the part file:

```yaml
# parts/power_board_a.yaml
driver: drivers.boards.PowerBoard
```

`PowerBoard` is your own class. If it has the attributes `part_number`, `revision` or `serial_number`, TesterKit compares them with the part file and with what you typed. Here a revision A board is on the bench:

```text
ERROR: revision: the unit (drivers.boards.PowerBoard) reports revision 'A', but --uut-revision says 'B'
  Fix: connect the right unit, or select the part file for that revision
```

- **The report never chooses the part.** It only checks it.
- **The board must answer before the bench powers it,** because it is read before the station's instruments connect. If yours can't, compare it in a [setup step](../sequences/setup-and-cleanup.md) of the sequence.
- **With [mocks](../stations/mocks.md), objects that take the place of drivers,** there is no check.

## Related pages

- [Run selection](run-selection.md): the order in which each file is chosen.
- [Unit identity](unit-identity.md): what the run records about the unit.
