# Describe a part

You turn a datasheet table into a [part](parts.md) file, so that limits can use its values. You need the datasheet, the names of the test points, and to know what a [characteristic](characteristics.md) is.

The board is the 3.3 V converter of the tutorial. These specified values are an example:

| Table 1 | Conditions | Min | Typ | Max | Unit |
|---|---|---|---|---|---|
| Input voltage | | 4.5 | 5.0 | 5.5 | V |
| Output voltage | 0 to 60 °C | 3.234 | 3.3 | 3.366 | V |
| | above 60 to 85 °C | 3.201 | 3.3 | 3.399 | V |
| Idle current | | | | 60 | mA |

## Part file

Create `parts/buck_3v3.yaml` and start with what identifies the product:

```yaml
# parts/buck_3v3.yaml
part_number: DEMO-BUCK-3V3
name: Demo 3.3 V Buck Converter
revision: A
datasheet: docs/buck_3v3.pdf
```

Copy the part number and revision as they are printed on the unit, because a run finds the file by them. `datasheet` is a note for people: TesterKit doesn't open the file.

## Pins

Below that, add each point that you measure or drive, with its marking on the board and its net in the schematic:

```yaml
# parts/buck_3v3.yaml
pins:
  TP_VIN: {designator: TP1, net: VIN_5V, type: power}
  TP_VOUT: {designator: TP2, net: VOUT_3V3}
  TP_GND: {designator: TP3, net: GND, type: ground}
```

The names are your own. `TP1`, `TP2` and `TP3` are the markings on this board.

## Characteristics

Then add an entry for each parameter of the table, and a band for each of its rows:

```yaml
# parts/buck_3v3.yaml
characteristics:
  input_voltage:
    function: dc_voltage
    direction: input
    unit: V
    pin: TP_VIN
    bands:
      - value: 5.0
        accuracy: {pct_reading: 10}

  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    datasheet_ref: "Table 1, output voltage"
    bands:
      - when: {temperature: {low: 0, high: 60, unit: degC}}
        value: 3.3
        accuracy: {pct_reading: 2}
      - when: {temperature: {low: 60, high: 85, unit: degC, comparator: GTLE}}
        value: 3.3
        accuracy: {pct_reading: 3}

  idle_current:
    function: dc_current
    direction: input
    unit: A
    pin: TP_VIN
    bands:
      - value: 0.06
```

`GTLE` means above 60 and up to 85, so 60 °C belongs to the first band.

How the columns become `value` and `accuracy`:

| The datasheet gives | Write |
|---|---|
| a value with an equal deviation up and down | the value, and `accuracy` as `{pct_reading: 2}` (percent) or `{absolute: 0.066}` |
| a minimum and maximum, not symmetric, such as 3.2 to 3.45 V | the middle, `value: 3.325`, and half the width, `accuracy: {absolute: 0.125}` |
| only a maximum | the maximum as `value`, and `comparator: LE` (less than or equal) in the limit |
| only a minimum | the minimum as `value`, and `comparator: GE` (greater than or equal) in the limit |

**Convert every number to the `unit` of the characteristic,** as 60 mA to 0.06 A here.

**The comparator belongs in the limit, not in the part.** For the idle current, write `{characteristic: idle_current, comparator: LE}`. Without it, only exactly 0.06 A passes.

## Check

Check the file:

```bash
testerkit validate parts/buck_3v3.yaml
```

```text
parts/buck_3v3.yaml OK

1 passed, 0 failed
```

Compare the pin names in `characteristics` with those under `pins` yourself: [a misspelled one isn't reported](pins.md#characteristic-location).

Then [link a limit](../limits/derive-limits.md) to each characteristic and run the tests. For a step that sweeps 25 and 85 °C and one that measures the idle current, `testerkit show` prints the datasheet's values as limits. The instruments here are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values, and no chamber is involved:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.234 to 3.366  at temperature=25
  v_rail: 3.31 V [passed]  limit 3.201 to 3.399  at temperature=85
  i_idle: 0.042 A [passed]  limit <= 0.06
```

**The sweep only states the temperature; it doesn't heat the board.** On a bench, the test has to set the chamber and wait until the board has reached the temperature, as in [Vary a limit](../limits/vary-a-limit.md). Otherwise the limit for 85 °C is applied to a cold board.

## Related pages

- [Datasheet to tests](../ai-agents/datasheet-to-tests.md): let an AI agent write the file.
- [Validation](../configuration/validation.md): what the check finds.
- [Matching](../stations/matching.md): find a station for the part.
