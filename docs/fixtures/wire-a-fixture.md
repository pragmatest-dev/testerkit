# Wire a fixture

At the end you have a fixture file that says how your board is wired to the bench, checked against the part and the station. You need a [part file](../parts/describe-a-part.md) with the board's pins and a [station file](../stations/set-up-a-station.md) with the instruments.

The names here are from the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments). Error messages are shown with the path shortened.

## Fixture file

Create a file in `fixtures/`. Its name is the name of the [test fixture](fixtures.md), the hardware between the board and the instruments:

```yaml
# fixtures/buck_3v3_bench.yaml
name: Buck 3.3 V Bench Fixture
parts: [buck_3v3]
connections:
  vin_source:
    uut_pin: TP_VIN
    instrument_role: psu
    instrument_channel: CH1
  vout_measure:
    uut_pin: TP_VOUT
    instrument_role: dmm
    instrument_channel: '1'
```

`parts` lists the parts it is for, by file name. To limit it to certain benches, add `stations` in the same way.

## Connections

Write one [connection](connections.md) for each pin and the instrument that a test uses there. If two instruments share a pin, give each a [`function`](connections.md#connection-fields).

1. Give it a name that says what it is for, such as `vout_measure`. Results show the name.
2. Copy `uut_pin` from the `pins` of the part file.
3. Copy `instrument_role` from the `instruments` of the station file.
4. Write the channel the way your driver expects it. Put a number in quotes, because a channel is text.

If the wire goes through a switch, add a [route](routes.md).

## Check

```bash
testerkit fixture check buck_3v3_bench --part-definition buck_3v3
```

```text
fixture: buck_3v3_bench
  wiring: fits station bench_01
  passive fixture: no hardware to check
```

"Passive" means that the test fixture has no instruments of its own. If it has some, the command also connects to them and disconnects, as a run does. This operates the hardware only if your driver does so in `connect()` or `disconnect()`.

The station is the one that a run would choose. To check another one, add `--station-definition`. With `uut_pin: TP_OUT`, a pin that the part doesn't have, the check says:

```text
fixture 'buck_3v3_bench' connection 'vout_measure': `uut_pin: TP_OUT` is not a pin of part 'buck_3v3' (its pins: TP_GND, TP_VIN, TP_VOUT)
  Fix: use one of the part's pins, or remove 'buck_3v3' from the fixture's `parts:`
```

A run makes the same check when it starts.

**The wiring is checked only in the files.** The check doesn't find a wire at the wrong pin. For that, write a test that measures a known value before any supply is switched on, such as the resistance between two pins of a known good board, and put it first in your [sequence](../sequences/sequences.md).

To use the fixture in every run, add `default_fixture: buck_3v3_bench` to `testerkit.yaml`. For one run, use `pytest --fixture-definition buck_3v3_bench`.

## Fixture serial

If you have several copies of the test fixture, label each with a serial number and add `serialized: true` to the fixture file. Then give the number when you start a run. It is saved with the run:

```bash
pytest --fixture-serial-number FX-001
```

A run without the number still starts, unless the [policy](../profiles/policies.md#fixture-serial-number) `require_fixture_serial_number` is on. To record more about a copy, such as its location, add an [asset](../stations/assets.md).

## Related pages

- [Use connections in a test](use-connections.md): measure at a pin.
- [Connections](connections.md): every field, and two instruments on one pin.
- [Test several units at once](test-several-units.md): add a second position.
