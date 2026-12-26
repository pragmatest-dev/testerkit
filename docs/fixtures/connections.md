# Connections

A connection says that one pin of the unit under test (UUT) is wired to one instrument. For example, the test point `TP_VOUT` is wired to channel 1 of the multimeter.

Tests use connections to find the instrument for a pin. While a test loops over them, each reading is saved with its pin, instrument and channel, so you can see later where it was taken. A test that doesn't need this can use the instrument directly.

## Connection

Connections are in the file of a [test fixture](fixtures.md), the hardware between the UUT and the instruments. This is one of them, from the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments):

```yaml
# fixtures/buck_3v3_bench.yaml (under connections:)
vout_measure:
  uut_pin: TP_VOUT
  net: VOUT_3V3
  instrument_role: dmm
  instrument_channel: '1'
  instrument_terminal: hi
```

`vout_measure` is the name of the connection. You choose it, and results show it.

## Connection fields

| Field | Example | What it says |
|---|---|---|
| `instrument_role` | `dmm` | the [role](../stations/roles.md), the name of the instrument in the station file; required |
| `instrument_channel` | `'1'` | the channel of the instrument |
| `instrument_terminal` | `hi` | the terminal of the channel, such as `hi`, `lo` or `sense_hi`; any text, which TesterKit doesn't check |
| `uut_pin` | `TP_VOUT` | the [pin](../parts/pins.md) in the part file |
| `net` | `VOUT_3V3` | the name of the signal in the schematic; it can replace the pin |
| `function` | `dc_voltage` | what is measured or supplied here |
| `route` | | the [route](routes.md) through a switch, if there is one |

A pin that no test asks for needs no connection. In the example, the ground pin `TP_GND` has none.

**A pin has one connection for each function.** To use a multimeter and an oscilloscope on one pin, give each its `function`, such as `dc_voltage` and `ac_voltage`. TesterKit doesn't choose between two connections that could both serve, so this is an error (the path is shortened):

```text
fixtures/dup.yaml: connections.b: connections `a` and `b` both wire pin `VOUT` with no `function:`
  Fix: add `function:` to tell them apart (for example dc_voltage and ac_voltage), or delete one
```

With one connection per function, a loop picks the right one. A lookup with `pins`, described below, can't tell them apart and stops with an error.

## Connection lookup

A test gets at the wiring in two ways:

- **`context.connections`** holds the connections of the test's step, and the test loops over them. [`context`](../tests/context.md) is an argument from TesterKit. The argument `connections` gives the same ones directly.
- **`pins`** looks up a pin by name. `pins["TP_VOUT"]` is the instrument wired to it.

```python
# tests/test_output.py
def test_output(context, dmm, verify):
    for connection in context.connections:
        verify("v_out", dmm.measure_dc_voltage(connection.instrument_channel))
```

`dmm` is the multimeter from the station file, and `measure_dc_voltage` is a method of your own driver. The board already has power.

**The loop doesn't operate the instrument.** It selects no channel and closes no switch. The test passes the channel to the driver, as here, and closes a [route](routes.md#automatic-switching) itself.

## Derived connections

A step seldom lists connections. It lists [characteristics](../parts/characteristics.md), the specified properties of the part. The part file says at which pin each one is found, and the fixture file says what is wired to that pin:

```text
characteristic rail_3v3  →  pin TP_VOUT  →  connection vout_measure  →  dmm, channel 1
```

If both the characteristic and the connection have a `function`, they have to agree. A characteristic with several pins gives one connection for each wired pin. A [limit that names a characteristic](../limits/spec-limits.md) has the same effect as listing it.

A step can also name connections itself, with `connections: [vout_measure]`. That works without a part file. If the step lists characteristics too, a connection at another pin is an error.

**A loop never skips a check silently.** A loop with no connection to visit stops the test with an error, because its checks would be missing from the results without a sign. A test whose step has connections and that never loops over them is an error too. [Use connections in a test](use-connections.md) shows the messages.

## Pins in results

Inside the loop, each measurement is saved with the connection it was taken at:

| Field | Value |
|---|---|
| `uut_pin` | `TP_VOUT` |
| `fixture_connection` | `vout_measure` |
| `instrument_role` | `dmm` |
| `instrument_channel` | `1` |

**Outside a loop, these fields are empty,** also when the instrument came from `pins`. The exception is a measurement with the same name as a characteristic: it gets that characteristic's connection, whatever the test really measured. Choose another name, such as `v_rail` for `rail_3v3`.

TesterKit saves what the file says. It can't tell if a wire is in the wrong place.

## Related pages

- [Use connections in a test](use-connections.md): the loop, step by step.
- [Wire a fixture](wire-a-fixture.md): write the file and check it.
- [Traceability](../data/traceability.md): everything a result says about its origin.
- [Fixture file](../reference/fixture-file.md): every setting.
