# Parts, stations and fixtures

Three kinds of file describe your bench. Together they let one test say "measure VOUT" and run on any bench, without naming an instrument or one of its inputs.

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter.

| File | Answers | Changes when |
|---|---|---|
| **Part**, in `parts/` | What is the board, and what should it do? | the design changes |
| **Station**, in `stations/` | Which instruments does this bench have, and where? | you change the bench |
| **Fixture**, in `fixtures/` | Which instrument is wired to which pin? | you change the wiring |

You don't need all three. Start with a station when you have real instruments. Add a part when limits should come from its specification. Add a fixture when tests should name pins instead of instruments.

> **"Fixture" has two meanings.** Here it's the physical one: the thing the board sits in. pytest also calls the arguments of a test [fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are). In these pages that is always "pytest fixture".

## One example of each

The part has two pins and one value it promises, 3.3 V ± 2% on VOUT:

```yaml
# parts/power_board.yaml
part_number: "PB-100"
pins:
  VIN: {designator: "J1.1", type: power}
  VOUT: {designator: "J1.3"}
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 2}
```

The [station](../set-up-the-bench/stations.md) has two instruments. `psu` and `dmm` are **roles**, the job each one does:

```yaml
# stations/bench_1.yaml
name: "Bench 1"
instruments:
  psu:
    type: psu
    driver: drivers.bench.PSU
    resource_name: "TCPIP::192.168.1.101::INSTR"
  dmm:
    type: dmm
    driver: drivers.bench.DMM
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

The fixture joins the two, a pin on one side and a role on the other:

```yaml
# fixtures/board_fixture.yaml
parts: [power_board]
stations: [bench_1]
connections:
  vin:
    uut_pin: VIN
    instrument_role: psu
    instrument_channel: "1"
  vout:
    uut_pin: VOUT
    instrument_role: dmm
```

## Use them in a test

`pins` gives you the instrument that is wired to a pin:

```python
# tests/test_wiring.py
def test_output_voltage(pins, verify):
    pins["VIN"].set_voltage(5.0)
    verify("output_voltage", pins["VOUT"].measure_dc_voltage())
```

There's no limit in the test. The reading has the same name as the characteristic in the part, so the limit comes from there:

```text
station:  bench_1   (the only station definition)
part:  power_board   (the only part definition)
fixture:  board_fixture   (the only fixture that fits)
tests/test_wiring.py::test_output_voltage PASSED

output_voltage: 3.31 V [passed]  limit 3.234 to 3.366
```

The run also saves the wiring of this reading: pin `J1.3`, connection `vout`, role `dmm`. When one channel turns out to be bad, you can find what was measured through it.

## Which one is used

If there's only one of a kind, TesterKit takes it. With several, you name one or set a default. A part has no default, so a unit is never tested as the wrong part. [How each file is picked](../run-and-operate/run-tests.md#how-each-file-is-picked) has the full order.

A fixture is loaded only when a test needs one, for example because it takes `pins`.

## When they don't match

The names in the fixture have to exist in the other two files. This is checked before anything is powered:

```text
ERROR: fixture: step 'tests/test_wiring.py::test_output_voltage' needs a fixture and none fits
  (fixtures found: board_fixture: `uut_pin: VOUTT` is not a pin of part 'power_board'
  (its pins: VIN, VOUT))
```

`testerkit validate` finds the same mistake without starting a run.

## What to change

[Ask what would make a number change](where-a-limit-comes-from.md#which-file-a-number-belongs-in), and you know its file. So when you

| do this | change |
|---|---|
| replace the meter with another model | the station |
| move the board to another bench | nothing in the part; write that bench's station, and its fixture if the wiring differs |
| get a new board revision that promises other values | the part |
| test two boards at once | the fixture: give it [sites](../build-tests/several-units.md#describe-the-sites) |

## Good to know

- **`pins["VOUT"]` gives you the instrument, not the channel.** If your driver needs one, pass it: `pins.channel("VOUT")` returns the `instrument_channel` from the fixture.
- **The file name is the name.** `stations/bench_1.yaml` is `bench_1` in commands and other files. The yield tables show [the PC's hostname](what-makes-results-comparable.md#the-same-unit) instead.
- **A limit in a test, sequence or profile replaces the part's limit.** See [Where a setting comes from](where-a-setting-comes-from.md).
- **One physical instrument has a file of its own,** with its serial number and calibration date. See [Serial numbers and calibration](../set-up-the-bench/serial-numbers-and-calibration.md).

## Open

- OPEN: How a part states its values is being redesigned. The part file above works today and will change with it.

## Next

Every key is in the [configuration reference](../reference/configuration.md).
