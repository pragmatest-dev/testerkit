# Routes

A route is the path through a switch that connects an instrument to a pin. For example, closing channel 101 of a switch card connects the multimeter to the output of the board, and closing channel 102 connects it to the input.

With a switch, one instrument can reach many pins. The route is part of the [test fixture](fixtures.md)'s file, so the test names the pin, and the channel numbers of the switch stay out of the code. Wires that go straight to an instrument need no route.

## Route

A route belongs to a [connection](connections.md), which says how a pin is wired. Here one multimeter, `dmm`, reaches two pins:

```yaml
# fixtures/switched.yaml
name: One multimeter through a switch card
connections:
  vout:
    uut_pin: VOUT
    instrument_role: dmm
    route:
      switch_role: scanner
      channels: ["101"]
      settling_ms: 20
  vin:
    uut_pin: VIN
    instrument_role: dmm
    route:
      switch_role: scanner
      channels: ["102"]
      settling_ms: 20
```

- `switch_role` is the name of the switch in the station file. In a run that uses this fixture, TesterKit treats that instrument as a switch, also when its `type` there says something else. With `type: switch`, it does so in every run, also one whose tests need no fixture.
- `channels` are the channels to close, written as the switch's driver expects them. A route can close several.
- `settling_ms` is the [settling time](#settling-time).

The switch needs a [driver](../stations/drivers.md) of yours with the methods `close_channels(channels)`, `open_channels(channels)` and `open_all()`.

## Automatic switching

**A call to an instrument closes the route to the pin.** You name the pin, and TesterKit switches. Don't operate the switch yourself:

```python
# tests/test_rails.py
import pytest


@pytest.mark.testerkit_connections(["vout", "vin"])
def test_rails(context, dmm, measure):
    for connection in context.connections:
        measure("v_pin", dmm.measure_dc_voltage(), unit="V")
```

The board already has power. The multimeter has one input and the switch selects the pin, so no channel is passed to `dmm`.

The switch closes 101 and the multimeter reads. At the second reading, the switch opens 101, then closes 102. [`measure`](../tests/measurements.md) saves each reading with its pin.

The loop by itself switches nothing. Before every call, TesterKit checks that the route of the call's connection is closed, waits the [settling time](#settling-time) after closing it, and keeps it closed until the call has returned. Before closing it, TesterKit [makes room](#routes-in-each-others-way). Other routes, such as one of a supply, stay closed.

### Connection of a call

| The call | The connection |
|---|---|
| `connection.instrument`, from a loop, `pins["VOUT"]` or `connections["vout"]` | that connection |
| `dmm` in a loop over connections of `dmm` | the one the loop is at |
| `dmm` anywhere else | the only one the fixture has for `dmm`, or for the channel the call passes as `channel` |

When that doesn't say which connection, nothing switches:

```python
def test_two_pins(pins, measure):
    vout, vin = pins["VOUT"], pins["VIN"]
    measure("v_out", vout.instrument.measure_dc_voltage(), unit="V", connection=vout)
    measure("v_in", vin.instrument.measure_dc_voltage(), unit="V", connection=vin)
```

Here `dmm.measure_dc_voltage()` could mean either pin.

A call is a method of your driver. Reading or setting a property counts too, a value the driver has stored in an attribute does not. Where TesterKit can't tell which it is, because the driver makes its attributes up, or the instrument is [shared by several sites](shared-instruments.md) and the site can't load the driver, it switches. What TesterKit itself does with an instrument, such as connecting it, closes no route.

### Checks

A value saved for a pin, in a loop or with `connection=`, whose instrument was not called while the pin's route was closed, is an error. The value is saved, as `errored`:

```text
ConfigError: `v_out` was saved for pin VOUT, but `dmm` was not connected to VOUT.
  Fix: take the reading with `dmm` in the loop. If another instrument measured it, name its connection: `connection=connections["<name>"]`
```

For example, a reading taken before the loop and saved in it. A value of another instrument, saved in the loop without `connection=`, counts as a reading of the loop's instrument. Name its connection. TesterKit misses it if the loop's instrument was called before.

A test that calls an instrument, wired only through routes, without the switch ever connecting it gets a warning. The outcome is unchanged, because a self-test of a meter is a good reason:

```text
ConfigWarning: tests/test_rails.py::test_rail used `dmm`, but the switch never connected it to a pin. A reading may be from an open input.
  `dmm` can reach: VOUT, VIN
  Fix: say which pin you mean, e.g. `pins["VOUT"].instrument` instead of `dmm`
```

### Closing by hand

Take `routes`, an argument from TesterKit, where the moment of switching matters. `for_pin` closes the route to a pin for as long as a `with` block lasts:

```python
def test_vout(dmm, routes, verify):
    with routes.for_pin("VOUT"):
        verify("v_out", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

A route closes under voltage if the supply is already on, and opening a path in series or under load can do harm. For a supply, a load or a meter that measures current, close and open by hand where the order matters.

Closing exactly a route's channels with your switch's driver counts as closing that route by hand. Opening them, with `open_channels` or `open_all`, marks the route open, so the next call closes it again.

A test can take `routes` in a fixture of any scope. The end of a `for_pin` block opens the route only if the block closed it, or if the same test or fixture had closed it before.

### Routes in each other's way

Two routes are in each other's way when they use the same instrument channel or a switch channel. TesterKit opens a closed one to make room only when all of this holds:

- a call closed it, not `routes` or your switch's driver
- the same test closed it, or the same fixture with a wider scope than the test
- it is on the same instrument channel

So a loop over two pins of one meter switches by itself. In every other case nothing switches, and the error names both pins, who closed the route, and what to do:

```text
RouteConflictError: cannot close the route to VIN: the route to VOUT was closed by the fixture `supply`, and both cannot be closed at once.
Fix: say in the fixture `supply` where the use of VOUT ends: make its calls in the fixture `supply` inside `with routes.for_pin("VOUT"):`.
```

The same holds when you close by hand, with `routes` or with the driver. The driver is checked before the channel closes, for the channels that the fixture file lists.

### Limits

- Two readings through `dmm` in one pass of a loop both read the loop's pin. To read another pin, look it up.
- Only the call itself is covered. A driver method that returns an iterator or a coroutine reads later, when another route may be closed.
- A call made from inside another call, such as a callback, can't switch a route the outer call uses. That is an error.
- Channels that you close with the switch's driver and that no route lists go unnoticed.

## Route ownership

**A closed route belongs to the run that closed it.** Each run opens only its own routes, because opening all channels could cut the power of a unit at another [site](sites.md), a position on the same test fixture.

A test that takes `routes`, `pins` or `connections` [reserves](../stations/reservation.md) the instruments and switch channels of all its site's connections before it starts. A test that takes an instrument with only one connection, such as `psu`, reserves that route's channels too. Another run that needs one of them waits until the test has finished. Sites with their own channels can use the switch at the same time, but they still take turns with a shared multimeter.

This works between runs of one user on one computer, if the switch has a `resource_name` in the station file. In any other case, two runs can operate the switch at the same time. Don't start them together. For a run whose fixture doesn't route through the switch, this protection, and opening what a killed run left closed, also need `type: switch` in the station file.

A class-scoped fixture keeps its channels of a switch for all tests of the class. If one of those tests takes the whole switch, the class keeps the whole switch from its first test, so other runs may wait longer.

**A route stays closed until the cleanup of whoever closed it has run,** also after a failure, so until the power is off again. A route closed by a test, or by a fixture of function scope, opens after the test's cleanup. A route closed while a wider fixture, such as `scope="class"`, is set up or cleaned up opens after that fixture's cleanup, and keeps its switch channels and its instrument reserved until then. This also opens what you closed by hand and left closed. A `for_pin` block that closed its route opens it when the block ends. **If the program is killed, the relays stay as they are.** Switch off the supplies by hand before you touch the unit. If the switch has a `resource_name`, the next run that uses it opens the channels that were left closed before its first test. Without one, they stay closed.

## Settling time

`settling_ms` is how long TesterKit waits after closing the channels, before the test goes on. It is 0 unless you set it. It covers the relays. If the signal itself needs longer, for example because the supply is switched on in the test, wait in the test.

## Recorded routes

Each closing and opening is saved as an [event](../data/events.md), `route.closed` or `route.opened`, with its time, connection, switch and channels:

```bash
testerkit events --event-type route.closed --json
```

A measurement doesn't name the switch channel. It names the connection, if it was taken in the loop or names it with `connection=`.

## Related pages

- [Shared instruments](shared-instruments.md): several sites on one instrument.
- [Channels](../data/channels.md): recorded readings of an instrument.
- [Fixture file](../reference/fixture-file.md): every setting.
