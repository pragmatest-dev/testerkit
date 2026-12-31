# 5. The part

You write the specification of the board in a file, and let the limit follow it. You need the project from [lesson 4](sequence.md). The instruments are still [mocks](../../stations/mocks.md).

## Starting point

The sequence has the limit 3.2 V to 3.4 V. Where the numbers come from isn't written anywhere.

## Part file

A [part](../../parts/parts.md) is a product you test. Create the folder `parts` and this file:

```yaml
# parts/power_board.yaml
part_number: PB-100
name: Power board
revision: A
pins:
  VIN: {designator: TP1, net: VIN_5V, type: power}
  VOUT: {designator: TP2, net: VOUT_3V3, type: signal}
  GND: {designator: TP3, net: GND, type: ground}
characteristics:
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - nominal: 3.3
```

`part_number` and `revision` are saved with each run. `pins` lists the points where you can measure or connect. For each, `designator` is the label on the board and `net` the signal in the schematic.

## Characteristic

A [characteristic](../../parts/characteristics.md) is one specified property. This one is named `rail_3v3`: a DC voltage that the board puts out, at pin `VOUT`, with the nominal value 3.3 V. `bands` is a list, because a value can differ with the conditions, such as the temperature. Here there is one.

## Linked limit

In the sequence, replace the two numbers with a tolerance in percent. The measurement has the name of the characteristic, so the limit is about it:

```yaml
# sequences/power_board.yaml
description: Power board checks
steps:
  - name: input_current
    test: tests/test_board.py::test_input_current
    limits:
      i_in: {high: 0.1, unit: A}
  - name: rail
    test: tests/test_board.py::test_rail
    sweeps:
      - {vin: [4.5, 5.0, 5.5]}
    limits:
      rail_3v3: {tolerance_pct: 3}
```

The limit for `i_in` stays a number, because the part file says nothing about the input current.

Run `pytest -v`. The project has one part, so the run uses it without being told. `testerkit show` prints the limit that was worked out, 3.3 V ± 3 %:

```text
Measurements:
  i_in: 0.05 A [passed]  limit <= 0.1
  rail_3v3: 3.31 V [passed]  limit 3.201 to 3.399  at vin=4.5
  rail_3v3: 3.31 V [passed]  limit 3.201 to 3.399  at vin=5
  rail_3v3: 3.31 V [passed]  limit 3.201 to 3.399  at vin=5.5
```

To see the limit follow the part, change `nominal` to 3.5 and run again. The same readings now fail, and the message names the characteristic:

```text
E       testerkit.execution.verify.LimitFailure: rail_3v3 = 3.31 V fails limit 3.395 ≤ rail_3v3 ≤ 3.605 V
E         spec: rail_3v3
```

Change it back to 3.3.

## Missing piece

The part file says that the rail is at pin `VOUT`. Nothing says which instrument is connected there, and the instruments are still Python code in `conftest.py`. The [next lesson](station-and-fixture.md) describes the bench.

## Related pages

- [Describe a part](../../parts/describe-a-part.md): write the file for your own product.
- [Spec limits](../../limits/spec-limits.md): how the limit is worked out.
- [`05-part-spec`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec): a similar project to download.
