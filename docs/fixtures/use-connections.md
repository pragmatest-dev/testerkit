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
        verify("v_rail", dmm.measure_dc_voltage("1"))
    finally:
        psu.disable_output()
```

`psu` and `dmm` are the instruments from the station file, and [`verify`](../tests/measurements.md) from TesterKit judges the reading. `"1"` is the channel. The reading is saved, but not where it was taken.

**With real instruments, this powers the board.** Check that 5 V and 0.5 A suit yours. The driver in the example is a placeholder whose methods take no channel. In your own, write `def measure_dc_voltage(self, channel)`.

## Step characteristics

In the [sequence](../sequences/sequences.md), the list of tests to run, say which [characteristic](../parts/characteristics.md) the step checks. It is a property in the part file:

```yaml
# sequences/output.yaml
steps:
  - name: output_voltage
    test: tests/test_output.py::test_output_voltage
    characteristics: [rail_3v3]
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
```

The limit is the value of `rail_3v3` in the part file, plus or minus 2 %: here 3.234 V to 3.366 V. The part file also says that `rail_3v3` is at pin `TP_VOUT`, and the fixture file connects that pin to `dmm`. Without a sequence, use the [marker](../configuration/settings-on-a-test.md) `@pytest.mark.testerkit_characteristics("rail_3v3")`.

## Connection loop

Measure in a loop over the step's connections:

```python
# tests/test_output.py
import time


def test_output_voltage(psu, dmm, context, verify):
    try:
        psu.set_voltage(5.0)
        psu.set_current_limit(0.5)
        psu.enable_output()
        time.sleep(0.5)  # until your rail has settled
        for connection in context.connections:
            channel = connection.instrument_channel
            verify("v_rail", dmm.measure_dc_voltage(channel))
    finally:
        psu.disable_output()
```

Run it with `pytest --sequence output`. The example's `testerkit.yaml` names the fixture. If yours doesn't, [add `--fixture`](fixtures.md#fixture-need).

The measurement now has `uut_pin` `TP_VOUT`, `fixture_connection` `vout_measure`, `instrument_role` `dmm` and `instrument_channel` `1`. `testerkit show <run id> -f json` writes a file that contains them.

**The loop doesn't select a channel.** Always pass `connection.instrument_channel` to the driver, or the test can measure at another pin than the one that is saved. If the wire goes through a switch, [close the route](routes.md#automatic-switching) in the loop.

A step with connections has to use them. The first version of the test, run in this step, is saved as `errored`:

```text
AssertionError: Test sequences/output.yaml::output_voltage declared connections but did not iterate ctx.connections. Declared connections must be consumed by the test body.
```

"Iterate `ctx.connections`" is the loop over `context.connections`.

### Several characteristics

If a step has characteristics at different pins, give each its own loop. Here the board already has power:

```python
# tests/test_board.py
def test_board(context, dmm, psu, verify):
    for connection in context.connections.for_characteristic("rail_3v3"):
        verify("v_rail", dmm.measure_dc_voltage(connection.instrument_channel))
    for connection in context.connections.for_characteristic("idle_current"):
        verify("i_idle", psu.measure_current(connection.instrument_channel))
```

In one common loop, the current would also be checked at the output pin. TesterKit stops the test there:

```text
ConfigError: i_idle: characteristic 'idle_current' is on pin TP_VIN, but connection 'vout_measure', on TP_VOUT, is the active one
  Fix: loop over `context.connections.for_characteristic('idle_current')`, or keep the limits of other characteristics off this step. A loop left by `break` keeps its connection active: take the check inside its own loop
```

## Pin lookup

To use one pin directly, take `pins` as an argument. The board already has power:

```python
# tests/test_pins.py
LIMIT = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_output_voltage(pins, verify):
    channel = pins.channel("TP_VOUT")
    verify("v_rail", pins["TP_VOUT"].measure_dc_voltage(channel), limit=LIMIT)
```

**A measurement taken this way is saved without the pin.** Don't give it the name of a characteristic: see [Pins in results](connections.md#pins-in-results). A pin with no connection is an error:

```text
KeyError: "No fixture connection for UUT pin 'TP_OUT'"
```

## Empty loop

A loop that visits nothing would skip its checks, and the test would pass. So it is an error. This one looks for `gnd_v`, a characteristic added at pin `TP_GND`, which the fixture file doesn't wire:

```text
ConfigError: connections: this loop has no connection to visit, so its checks would be skipped: none is in this step for gnd_v
  Fix: check the name; list it in the step's `characteristics:`, or give it a limit; state its `pin:` or `pins:` in the part; and connect that pin in the fixture, with a matching `function:`
```

If no fixture was chosen for the run, the message is:

```text
ConfigError: fixture: this test iterates `context.connections` for rail_3v3 but no fixture is selected
  Fix: pass --fixture <id> or set default_fixture in testerkit.yaml, or have the test take the `pins` fixture so the fixture that fits is chosen
```

"The `pins` fixture" is the argument `pins`. "The fixture that fits" is the test fixture.

A step without characteristics, connections or a limit from the part has no connections at all. `context.connections` is then `None`, and Python reports `'NoneType' object is not iterable`.

## Related pages

- [Connections](connections.md): how a connection is found.
- [Spec limits](../limits/spec-limits.md): limits from the part file.
- [Context](../tests/context.md): what else `context` holds.
