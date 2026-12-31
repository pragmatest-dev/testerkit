# Connections

A connection says that one pin of the unit under test (UUT) is wired to one instrument. For example, the test point `TP_VOUT` is wired to channel 1 of the multimeter.

Tests use connections to find the instrument for a pin. A reading taken in a loop over them, or one that names its connection, is saved with its pin, instrument and channel, so you can see later where it was taken. A test that doesn't need this can use the instrument directly.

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

**A supply and a meter on one pin.** A supply that feeds a pin and a meter that reads it are two connections. Give `function:` only to the one that measures:

```yaml
# fixtures/board.yaml (under connections:)
vin_supply:
  uut_pin: VIN
  instrument_role: psu      # feeds the pin: no function
vin_meter:
  uut_pin: VIN
  instrument_role: dmm
  function: dc_voltage      # measures
```

A characteristic with `function: dc_voltage` is then read through `vin_meter`. A connection without `function` fits any characteristic at its pin, so one of another function, such as a current with no meter wired for it, finds the supply.

With one connection per function, a loop picks the right one. A lookup with `pins`, described below, can't tell them apart and stops with an error that lists them. Use `connections["<name>"]` then.

## Connection lookup

A test gets a connection in three ways:

- **A loop** over `connections` visits the connections of the test's step. `connections` is an argument from TesterKit.
- **By name,** `connections["vout_measure"]`, for any connection of the fixture, also one the step doesn't list. `"vout_measure" in connections` is true for the same names. [Reservation](../stations/reservation.md) says when its instrument is taken.
- **By pin,** `pins["TP_VOUT"]`, for the one connection at that pin.

All three give the same kind of object. It has the fields of the fixture file, such as `instrument_channel` and `uut_pin`, and `instrument`, your driver for the instrument on that wire:

```python
# tests/test_output.py
def test_output(connections, verify):
    for connection in connections:
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("v_out", reading)
```

`measure_dc_voltage` is a method of your own driver. The board already has power.

**Pass the channel to the driver.** TesterKit never fills it in. A connection isn't the instrument, so `pins["TP_VOUT"].measure_dc_voltage()` is an error that names `connection.instrument`.

TesterKit warns when a driver used another channel than the wired one, also when a loop calls `dmm` directly:

```text
ConfigWarning: TP_VOUT is wired to channel 2 of dmm, but measure_dc_voltage used channel 1.
```

To read another pin on purpose inside a loop, take the reading from that connection's `instrument`, such as `vin.instrument`, which gives no warning. It warns only when it is sure. It says nothing for a channel written in another form, such as `"(@2)"` or `"1,2"`. It sees a channel only for a driver method with an argument named `channel`. It can't see it for a [mock](../stations/mocks.md), a driver whose argument has another name, or a driver with a property for each channel.

A switch [route](routes.md) of the connection closes when you first use its `instrument`.

## Derived connections

A step seldom lists connections. It lists [characteristics](../parts/characteristics.md), the specified properties of the part. The part file says at which pin each one is found, and the fixture file says what is wired to that pin:

```text
characteristic rail_3v3  →  pin TP_VOUT  →  connection vout_measure  →  dmm, channel 1
```

If both the characteristic and the connection have a `function`, they have to agree, also for a connection the step lists: a loop leaves out a listed connection of another function, such as a supply you list to switch it on by name. A connection without `function` fits any characteristic at its pin: leave it off to measure a current with a voltmeter across a resistor. A characteristic with several pins gives one connection for each wired pin. A test can name the characteristic itself, with `for_characteristic`, without the step listing it. A [limit](../limits/spec-limits.md) only judges: it adds no connection, also when it names a characteristic.

A step can also name connections itself, with `connections: [vout_measure]`. That works without a part file. If the step lists characteristics too, a connection at another pin is an error.

Where none of the listed connections measures the characteristic, the loop stops the test before it measures anything, and `testerkit validate` warns:

```text
ConfigError: connections: vin_volt measures dc_voltage, idle_current is dc_current
  Fix: list the connection that measures idle_current, leave `function` off `vin_volt` if it measures idle_current another way, or, for a value you calculate, take the connections by name, such as `connections["vin_volt"]`
```

A lookup by name, such as `connections["vin_volt"]`, gives any connection. To judge a value you calculate from several readings, such as a power from a voltage and a current, list the characteristic and the meters, read them by name and call `verify`.

**A loop with no connection to visit stops the test with an error,** because its checks would be missing from the results without a sign.

**Every loop visits all of them,** also the second one in a test. After a loop, also one left with `break`, the connection that was active before it is active again. This holds for loops inside each other.

A step that lists `connections` or `characteristics`, with a test that passes and uses none of their connections, gives a warning. The outcome is unchanged. A loop, a lookup by pin or name, and `connection=` count as using one. [Use connections in a test](use-connections.md) shows the messages.

## Pins in results

In a loop, or with `connection=` in [`verify` or `measure`](../reference/python-verbs.md#verify), a measurement is saved with its connection:

| Field | Value |
|---|---|
| `uut_pin` | `TP_VOUT` |
| `fixture_connection` | `vout_measure` |
| `instrument_role` | `dmm` |
| `instrument_channel` | `1` |

```python
vout = pins["TP_VOUT"]
reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
verify("v_rail", reading, limit={"low": 3.2, "high": 3.4}, connection=vout)
```

In a loop, the loop's connection is used unless the call names another. **Outside a loop and without `connection=`, these fields are empty,** also when the reading came from `pins`. The exception is a measurement with the same name as a characteristic: it gets that characteristic's connection, whatever the test really measured. Where the reading is taken somewhere else, measure in a loop or name the connection.

TesterKit saves what the file says. It can't tell if a wire is in the wrong place.

## Related pages

- [Use connections in a test](use-connections.md): the loop, step by step.
- [Wire a fixture](wire-a-fixture.md): write the file and check it.
- [Traceability](../data/traceability.md): everything a result says about its origin.
- [Fixture file](../reference/fixture-file.md): every setting.
