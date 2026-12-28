# Pins

A pin is a point of the unit that you measure or drive, such as the test point TP2 on a board's 3.3 V output. A [part](parts.md) lists its pins by name.

The specified values, the fixture's wiring and the saved readings all use that name, so a reading says where on the board it was taken. If your part file is only used for limits, each [characteristic](characteristics.md) still has to state a pin, a net or a signal group.

## Pin

These are the pins of the [`05-part-spec` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec):

```yaml
# parts/buck_3v3.yaml (under pins:)
TP_VIN:
  designator: TP1
  net: VIN_5V
  type: power
TP_VOUT:
  designator: TP2
  net: VOUT_3V3
  type: signal
TP_GND:
  designator: TP3
  net: GND
  type: ground
```

- `TP_VOUT` is the pin's name. You choose it, and all other files use it.
- `designator` is the marking on the board or in the schematic, such as `TP2` or `J1.3`. It is required.
- `net` is the name of the net in the schematic.
- `type` says what the pin is for.
- `description` is an optional text.

## Characteristic location

A characteristic says where it applies with one of these:

| Setting | Example | Where it applies |
|---|---|---|
| `pin` | `pin: TP_VOUT` | one pin |
| `pins` | `pins: [TP_VOUT, J_VOUT]` or `pins: "GPIO[0:7]"` | several pins, here with `J_VOUT`, a connector pin on the same net; the second form is `GPIO0` to `GPIO7` |
| `net` | `net: VOUT_3V3` | a net |
| `signal_group` | `signal_group: sensor_bus` | the pins of a [signal group](signal-groups.md) |

With none of them, the file is refused:

```text
parts/buck_3v3.yaml: characteristics.rail_3v3: Value error, Characteristic must specify physical interface: pin, pins, net, or signal_group
```

Messages on this page show the path shortened.

**For a loop over [connections](../fixtures/connections.md), the wires of the fixture, use `pin` or `pins`.** A characteristic with only `net` or `signal_group` gives the loop no connection, and the step is errored.

**A pin in a characteristic has to be under `pins`,** when the part lists pins. `testerkit validate` reports it, and a run stops before the first test:

```text
parts/buck_3v3.yaml: characteristics.rail_3v3.pin: pin 'TP_VOTU' is not under the part's `pins:`
  Fix: did you mean 'TP_VOUT'? write one of the part's pins (TP_GND, TP_VIN, TP_VOUT), or add it under `pins:`
```

In a fixture, a wrong pin is found when a run starts, and by `testerkit validate` if the fixture names the part under `parts:`:

```text
fixtures/buck_3v3_bench.yaml: fixture 'buck_3v3_bench' connection 'vout_measure': `uut_pin: VOUT` is not a pin of part 'buck_3v3' (its pins: TP_GND, TP_VIN, TP_VOUT)
```

## Nets

Pins with the same `net` are one electrical point. If the output goes to `TP_VOUT` and `J_VOUT`, and the fixture is wired to one of them, the connection serves both. For this, the connection has to state the same `net`.

A connection that states another `net` than its pin's is refused, by `testerkit validate` and before the first test:

```text
fixtures/buck_3v3_bench.yaml: fixture 'buck_3v3_bench' connection 'vout_measure': `net: VOUT_5V` is not the net of `uut_pin: TP_VOUT`, which part 'buck_3v3' puts on net 'VOUT_3V3'
  Fix: write `net: VOUT_3V3`, or correct the pin's `net:` in the part
```

**TesterKit doesn't check for two sources on one net.** `testerkit validate` accepts a fixture that connects two power supply outputs to pins of the same net. Check this in the schematic of your fixture.

## Pin types

| Type | For |
|---|---|
| `signal` | what is measured or driven; the default |
| `power` | supply inputs and outputs |
| `ground` | the return |
| `reference` | a voltage reference |

A run doesn't use the type. The [System designer](../operator-ui/designer.md), the page for drawing a fixture's wiring, does: it connects `ground` pins to the low terminals of the instruments, and treats the other types alike.

## Pins in results

A reading taken in a loop over connections, or with [`connection=`](../fixtures/use-connections.md), is saved with the pin, as `uut_pin`. The example 05 has no fixture. With one that connects `TP_VOUT` to the multimeter, as in the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), `testerkit show <run_id> -f json` writes a report with these fields, among others:

```json
"measurement_name": "v_rail",
"characteristic": "rail_3v3",
"uut_pin": "TP_VOUT",
"fixture_connection": "vout_measure",
"instrument_role": "dmm",
"instrument_channel": "1"
```

Both examples use mock instruments. Without a loop, `uut_pin` is empty, with one exception: a reading named after a characteristic, such as `verify("rail_3v3", ...)`, gets the designator of its pin, `TP2`, instead of the name. A search for `TP_VOUT` then misses it.

[Traceability](../data/traceability.md) explains the other fields.

## Related pages

- [Connections](../fixtures/connections.md): wire a pin to an instrument.
- [Characteristics](characteristics.md): the specified values at a pin.
- [Part file](../reference/part-file.md): every setting.
