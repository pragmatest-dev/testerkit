# Several products on one bench

One bench often tests two products, or two revisions of one board. Then every run needs the right sequence, fixture and part, and one day somebody picks the wrong one. A board judged by another board's limits can pass.

This page makes the right choice short and shows what catches a wrong one. With one product, TesterKit picks the only files there are.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## One file for each revision

Write a [part](../fundamentals/parts-stations-and-fixtures.md) for each product, and one for each revision whose values differ. `base` takes over everything the new file doesn't state:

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
      - value: 3.0
        accuracy: {pct_reading: 2}
```

`power_board_a.yaml` has `part_number: "PB-100"`, `revision: "A"` and 3.3 V.

> **Give every part file a `revision`.** One without it accepts any revision, so a new board is judged by the old values and nobody is told.

## One name for the rest

The [station](../set-up-the-bench/stations.md) is the same for all. Put the sequence and the fixture together in a [profile](../build-tests/profiles.md) for each product:

```yaml
# profiles/power_board.yaml
description: Power board, all revisions
sequence: power_board
fixture: power_nest
stations: [bench_1]
```

The fixture says which parts fit in it:

```yaml
# fixtures/power_nest.yaml
parts: [power_board_a, power_board_b]
connections:
  vin: {uut_pin: VIN, instrument_role: psu}
  vout: {uut_pin: VOUT, instrument_role: dmm}
```

Then name the profile and the unit:

```bash
pytest --test-profile power_board --uut-part-number PB-100 --uut-revision B --uut-serial PB-0001
```

```text
profile:  power_board   (--test-profile)
station:  bench_1   (the only station definition)
part:  power_board_b   (--uut-part-number)
sequence:  power_board   (from profile power_board)
fixture:  power_nest   (profile)

output_voltage: 3.01 V [passed]  limit 2.94 to 3.06
```

A profile can't choose the part. In the operator UI, **Part** and **Profile** are two fields of [the form](launch-a-test.md).

## What TesterKit checks

| Mistake | What happens |
|---|---|
| No part number, or no revision when there are several | Stops and lists them. In a [phase that counts](../fundamentals/phases.md), it asks the operator and shows the choices |
| A part number or revision no file has | Stops |
| The profile's fixture isn't for this part | Stops |
| The profile isn't for this station | Stops |
| The wrong part number or revision, chosen from those that exist | **Nothing**, if the fixture takes both |
| Another product's sequence, with no profile | **Nothing**, unless a test needs a fixture that doesn't fit |
| The serial number of another product | **Nothing.** This board joins [the other one's history](../fundamentals/what-makes-results-comparable.md#the-same-unit) |
| The wrong board or fixture on the bench | **Nothing.** TesterKit can't see it |

Each stop comes before anything is switched on:

```text
ERROR: parts: part 'sensor_board' is not in the `parts:` list of fixture 'power_nest': ['power_board_a', 'power_board_b']
```

So always start with a profile, name the fixture in it, and leave `default_sequence` and `default_profile` out of `testerkit.yaml` on a bench like this.

## Let the board say what it is

Only the board can settle the rest. A number somebody typed or scanned is a claim, and a number the board reports is evidence. If it has something to read before power, such as an ID chip or a resistor, compare that with what was chosen:

```python
# tests/bench.py
def right_board(context, id_reader):
    unit = context.run.uut
    chosen = f"{unit.part_number} {unit.revision}"
    found = id_reader.read()
    if found != chosen:
        raise RuntimeError(f"the board in the fixture is {found}, the run is for {chosen}")
```

Make it the first [setup](../build-tests/sequences.md#turn-things-on-and-off) step of every sequence. `id_reader` is an instrument in your station file. With revision B in the fixture and A chosen, the board is never powered:

```text
sequences/power_board.yaml::right_board FAILED
sequences/power_board.yaml::power_on SKIPPED (step 'power_on' not run: setup step 'right_board' errored)
sequences/power_board.yaml::output SKIPPED (step 'output' not run: setup step 'right_board' errored)
sequences/power_board.yaml::power_off PASSED
E   RuntimeError: the board in the fixture is PB-100 B, the run is for PB-100 A
```

It raises an error, so the run is [errored](../fundamentals/outcomes.md) and the board isn't counted as bad.

**If the board can talk without the bench's supply,** name its driver in the part file, as `driver: drivers.boards.PowerBoard`. If the driver has `part_number`, `revision` or `serial_number`, TesterKit compares them before the first step:

```text
ERROR: revision: the unit (drivers.boards.PowerBoard) reports revision 'A', but --uut-revision says 'B'
  Fix: connect the right unit, or select the part file for that revision
```

With `--mock-instruments` this check is off.

## Good to know

- **Make the fixtures differ too.** A key or a connector that fits one product only works when every file is wrong.
- **Read the first lines of a run.** They name the part, the sequence and the fixture that were used.

[How each file is picked](run-tests.md#how-each-file-is-picked) has the full order.
