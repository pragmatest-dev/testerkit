# Use connections in a test

At the end you have a test that measures at the pin of a specified property, and results that name the pin and the instrument. You need a [fixture file](wire-a-fixture.md) that wires the pin.

The example adds a test to the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), where the instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. Without a file with connections, the test looks like this:

```python
# tests/test_output.py
import time


def test_output_voltage(psu, dmm, verify):
    try:
        psu.set_voltage(5.0)
        psu.set_current_limit(0.5)
        psu.enable_output()
        time.sleep(0.5)  # until your rail has settled
        verify("rail_3v3", dmm.measure_dc_voltage("1"))
    finally:
        psu.disable_output()
```

`psu` and `dmm` are the instruments from the station file, and [`verify`](../tests/measurements.md) from TesterKit judges the reading. `"1"` is the channel. The reading is saved, but not where it was taken.

**With real instruments, this powers the board.** Check that 5 V and 0.5 A suit yours. The driver in the example is a placeholder. In your own, a method that reads a channel takes it as an argument named `channel`.

## Step characteristics

In the [sequence](../sequences/sequences.md), the list of tests to run, say which [characteristic](../parts/characteristics.md) the step checks. It is a property in the part file:

```yaml
# sequences/output.yaml
steps:
  - name: output_voltage
    test: tests/test_output.py::test_output_voltage
    characteristics: [rail_3v3]
    limits:
      rail_3v3: {tolerance_pct: 2}
```

The limit is the value of `rail_3v3` in the part file, plus or minus 2 %: here 3.234 V to 3.366 V. It only judges the reading. `characteristics` says where the step measures: the part file says that `rail_3v3` is at pin `TP_VOUT`, and the fixture file connects that pin to `dmm`. Without a sequence, use the [marker](../configuration/settings-on-a-test.md) `@pytest.mark.testerkit_characteristics("rail_3v3")`.

## Connection loop

Measure in a loop over the step's connections:

```python
# tests/test_output.py
import time


def test_output_voltage(psu, connections, verify):
    try:
        psu.set_voltage(5.0)
        psu.set_current_limit(0.5)
        psu.enable_output()
        time.sleep(0.5)  # until your rail has settled
        for connection in connections:
            reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
            verify("rail_3v3", reading)
    finally:
        psu.disable_output()
```

Run it with `pytest --sequence output`. The example's `testerkit.yaml` names the fixture. If yours doesn't, [add `--fixture-definition`](fixtures.md#fixture-need).

The measurement now has `uut_pin` `TP_VOUT`, `fixture_connection` `vout_measure`, `instrument_role` `dmm` and `instrument_channel` `1`. `testerkit show <run id> -f json` writes a file that contains them.

`connection.instrument` is the multimeter wired there. **Pass it `connection.instrument_channel`.** TesterKit never fills the channel in, and a call without it can measure at another pin than the one that is saved. TesterKit [warns when it can see that](connections.md#connection-lookup). If the wire goes through a switch, [close the route](routes.md#closing-a-route) first: `connection.instrument` doesn't.

A step that lists characteristics or connections is expected to use them. The first version of the test, run in this step, passes with a warning (the path is shortened):

```text
ConfigWarning: sequences/output.yaml::output_voltage: The step lists characteristics: [rail_3v3], but the test used none of their connections.
```

### Several characteristics

To measure at the pins of several characteristics, give each its own loop with `for_characteristic`. The step need not list them: the part and the fixture say where each one is. Here the board already has power:

```python
# tests/test_board.py
def test_board(connections, verify):
    for connection in connections.for_characteristic("rail_3v3"):
        verify("rail_3v3", connection.instrument.measure_dc_voltage(connection.instrument_channel))
    for connection in connections.for_characteristic("idle_current"):
        verify("idle_current", connection.instrument.measure_current(connection.instrument_channel))
```

In one common loop, the current would also be checked at the output pin. TesterKit stops the test there:

```text
ConfigError: idle_current: characteristic 'idle_current' is on pin TP_VIN, but connection 'vout_measure', on TP_VOUT, is the active one
  Fix: loop over `connections.for_characteristic('idle_current')`, or keep the limits of other characteristics off this step.
```

### A test that serves several steps

A test that measures whatever its step is about loops plainly, under a name that says what it measures. Each step lists the characteristic and states the limit under the test's name:

```python
# tests/test_supply.py
def test_voltage(connections, verify):
    for connection in connections:
        verify("voltage", connection.instrument.measure_dc_voltage(connection.instrument_channel))
```

```yaml
# sequences/supply.yaml
steps:
  - name: output
    test: tests/test_supply.py::test_voltage
    characteristics: [rail_3v3]
    limits:
      voltage: {tolerance_pct: 2}
  - name: input
    test: tests/test_supply.py::test_voltage
    characteristics: [input_voltage]
    limits:
      voltage: {tolerance_pct: 5}
```

A limit that states only a tolerance takes the step's one characteristic. With none listed, or several, name it in the limit.

## Lookup by pin or name

To measure at one pin, take `pins` as an argument. `pins["TP_VOUT"]` is the connection at that pin. The board already has power:

```python
# tests/test_pins.py
LIMIT = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_output_voltage(pins, verify):
    vout = pins["TP_VOUT"]
    reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
    verify("rail_3v3", reading, limit=LIMIT, connection=vout)
```

`connection=vout` saves the reading with the pin, instrument and channel. Without it, the reading is saved without them. A pin with no connection is an error:

```text
KeyError: "No fixture connection for UUT pin 'TP_OUT'"
```

For a pin with two instruments, such as a load and a meter, `pins` lists both connections in an error. Look one up by its name with the argument `connections`:

```python
def test_output_voltage(connections, verify):
    vout = connections["vout_measure"]
    reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
    verify("rail_3v3", reading, limit=LIMIT, connection=vout)
```

A name works without listing it in the step. A name the fixture doesn't have is an error that lists the ones it has. In a step that lists characteristics or connections, the instrument of an unlisted name is [reserved](../stations/reservation.md) when the test first uses it, and the test doesn't wait for it.

## Empty loop

A loop that visits nothing would skip its checks, and the test would pass. So it is an error. This one is in a step that lists `gnd_v`, a characteristic added at pin `TP_GND`, which the fixture file doesn't wire:

```text
ConfigError: connections: this loop has no connection to visit, so its checks would be skipped: no connection of the fixture is at gnd_v
  Fix: state its `pin:` or `pins:` in the part, and connect that pin in the fixture, with a matching `function:`
```

If no fixture was chosen for the run, the message is:

```text
ConfigError: fixture: this test loops over `connections` for rail_3v3 but no fixture is selected
  Fix: pass --fixture-definition <id> or set default_fixture in testerkit.yaml, or take `pins` or `connections` as an argument of the test, so the fixture that fits is chosen
```

"The fixture that fits" is the test fixture.

A plain loop in a step that lists no characteristics or connections has nothing to visit, also when a limit of the step names a characteristic. The error says what to add:

```text
ConfigError: connections: this loop has no connection to visit, so its checks would be skipped: the step lists no `characteristics:` or `connections:` that select one
  Fix: add `characteristics: [rail_3v3]` to the step (on a test, `@pytest.mark.testerkit_characteristics("rail_3v3")`), or loop over `connections.for_characteristic("rail_3v3")`
```

## Related pages

- [Connections](connections.md): how a connection is found.
- [Spec limits](../limits/spec-limits.md): limits from the part file.
- [Context](../tests/context.md): what else `context` holds.
