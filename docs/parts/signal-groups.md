# Signal groups

A signal group is a set of [pins](pins.md) that belong together as a bus, such as the data and clock lines of an I2C interface.

It records the bus in the [part](parts.md) file: which pins form it, what each line does and at what speed it runs. **It is a description. TesterKit doesn't talk on the bus,** and it doesn't connect the pins for you. For tests that measure single pins, you don't need one.

## Signal group

```yaml
# parts/sensor_board.yaml
part_number: SENSOR-1
pins:
  SDA: {designator: J2.1, net: SDA}
  SCL: {designator: J2.2, net: SCL}
signal_groups:
  sensor_bus:
    protocol: i2c
    signals:
      - {pin: SDA, role: data}
      - {pin: SCL, role: clock}
    parameters:
      frequency: 400000
```

- `sensor_bus` is the group's name. You choose it.
- `protocol` is the kind of bus, such as `i2c`, `spi` or `uart`. Any text is accepted.
- `parameters` holds what you want to note about the bus, here its clock frequency in hertz. The names and units are yours, and TesterKit doesn't check them.

`testerkit part show sensor_board` prints the group with the rest of the part.

## Signals

Each entry under `signals` is one line of the bus:

- `pin` is a name under `pins`.
- `role` is what the line does, in your own words, such as `data`, `clock` or `chip_select`.
- `index` is an optional number, for the lines of a parallel bus.

**A misspelled pin isn't reported,** neither by `testerkit validate` nor by a run.

## Use in characteristics

A [characteristic](characteristics.md) can apply to the whole group instead of a pin, for example the high level of the bus lines. Add this to the file:

```yaml
# parts/sensor_board.yaml
characteristics:
  bus_level:
    function: dc_voltage
    direction: output
    unit: V
    signal_group: sensor_bus
    bands:
      - nominal: 3.3
        accuracy: {pct_reading: 2}
```

What this does today:

- **Limits work as for a pin.** A limit linked to `bus_level` is 3.234 to 3.366 V.
- **A loop over [connections](../fixtures/connections.md), the wires of the fixture, doesn't find the group's pins.** The step is errored:

```text
connections: this loop has no connection to visit, so its checks would be skipped: no connection of the fixture is at bus_level
```

To measure each line in such a loop, state the pins as well:

```yaml
# parts/sensor_board.yaml (under characteristics:)
bus_level:
  function: dc_voltage
  direction: output
  unit: V
  signal_group: sensor_bus
  pins: [SDA, SCL]
  bands:
    - nominal: 3.3
      accuracy: {pct_reading: 2}
```

The loop then visits each of these pins that the fixture connects, and the reading is saved with its pin. A misspelled name after `signal_group` isn't reported either.

## Related pages

- [Pins](pins.md): name the points of the unit.
- [Characteristics](characteristics.md): the specified values.
- [Part file](../reference/part-file.md): every setting.
