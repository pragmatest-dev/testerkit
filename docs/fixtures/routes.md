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
      settling_seconds: 0.02
  vin:
    uut_pin: VIN
    instrument_role: dmm
    route:
      switch_role: scanner
      channels: ["102"]
      settling_seconds: 0.02
```

- `switch_role` is the name of the switch in the station file. In a run that uses this fixture, TesterKit treats that instrument as a switch, also when its `type` there says something else. With `type: switch`, it does so in every run, also one whose tests need no fixture.
- `channels` are the channels to close, written as the switch's driver expects them. A route can close several.
- `settling_seconds` is the [settling time](#settling-time).

The switch needs a [driver](../stations/drivers.md) of yours with the methods `close_channels(channels)`, `open_channels(channels)` and `open_all()`.

## Automatic switching

`routes`, an argument from TesterKit, closes the route to a pin for as long as a `with` block lasts:

```python
# tests/test_rails.py
import pytest


@pytest.mark.testerkit_connections(["vout", "vin"])
def test_rails(connections, routes, dmm, measure):
    for connection in connections:
        with routes.for_pin(connection.uut_pin):
            measure("v_pin", dmm.measure_dc_voltage(), unit="V")
```

The board already has power. The multimeter has one input and the switch selects the pin, so no channel is passed to `dmm`.

The switch closes 101, the multimeter reads, the switch opens 101, and the same follows with 102. [`measure`](../tests/measurements.md) saves each reading with its pin.

**The loop alone closes nothing, and neither does `dmm`.** Without the `with` block, this test also passes: it reads an open input and saves the value as that of the pin. Take the reading from the connection's `instrument`, or use `routes`.

A connection's `instrument` switches by itself, whether it came from a loop, `pins["VOUT"]` or `connections["vout"]`. The route closes at the first use and stays closed until the test ends:

```python
vout = pins["VOUT"]
measure("v_pin", vout.instrument.measure_dc_voltage(), unit="V", connection=vout)
```

So a test can use only one pin per instrument channel this way, and a loop over two such pins needs the `with` block above. The second pin is otherwise an error:

```text
RouteConflictError: Cannot activate route for 'vin': instrument channel (dmm, None) is already routed to 'vout'
```

## Supply through a switch

**Don't switch a supply that must stay on over several tests through a route. Wire it directly to the pin.** A route that a connection's `instrument` closed opens at the end of each test, while the supply is still on. Each step of a [sequence](../sequences/sequences.md) counts as a test, also a setup or cleanup step, and so does each value of a [sweep](../tests/sweeps.md) and each attempt of a retry.

For example, a setup step switches the supply on with `pins["VIN"].instrument`, and the next step measures the output:

1. The first step closes the route and switches the supply on. At its end, the relay opens under load.
2. The next step measures a board without power. There is no message, and a limit such as "at most 0.1 V" passes.
3. The cleanup step closes the relay again with the supply on, so the board gets power for a moment, and then switches the supply off.

The same happens when a [class-scoped fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session) switches the supply on: from the second test of the class, the board has no power. `reserve` in a sequence doesn't change it: it keeps the instrument, not the route.

If the supply has to go through the switch, switch it on and off in one test, with the switch-off in a `finally`, so that it also runs after a failure.

## Route ownership

**A closed route belongs to the run that closed it.** Each run opens only its own routes, because opening all channels could cut the power of a unit at another [site](sites.md), a position on the same test fixture.

A test that takes `routes` or `pins` [reserves](../stations/reservation.md) the instruments and switch channels of all its site's connections before it starts. A test that takes `connections` reserves those of what its step lists, or all of them when it lists nothing. Another run that needs one of them waits until the test has finished. Sites with their own channels can use the switch at the same time, but they still take turns with a shared multimeter.

This works between runs of one user on one computer, if the switch has a `resource_name` in the station file. In any other case, two runs can operate the switch at the same time. Don't start them together. For a run whose fixture doesn't route through the switch, this protection, and opening what a killed run left closed, also need `type: switch` in the station file.

A class-scoped fixture keeps its channels of a switch for all tests of the class. If one of those tests takes the whole switch, the class keeps the whole switch from its first test, so other runs may wait longer.

A route is opened when its `with` block ends or, for a route that a connection's `instrument` closed, at the end of the test, also after a failure. **If the program is killed, the relays stay as they are.** Switch off the supplies by hand before you touch the unit. If the switch has a `resource_name`, the next run that uses it opens the channels that were left closed before its first test. Without one, they stay closed.

## Settling time

`settling_seconds` is how long TesterKit waits after closing the channels, before the test goes on. It is 0 unless you set it. It covers the relays. A run stopped during this wait opens them again. If the signal itself needs longer, for example because the supply is switched on in the test, wait in the test.

## Recorded routes

Each closing and opening is saved as an [event](../data/events.md), `route.closed` or `route.opened`, with its time, connection, switch and channels:

```bash
testerkit events --event-type route.closed --json
```

A measurement doesn't name the switch channel. It names the connection, if it was taken in the loop.

## Related pages

- [Shared instruments](shared-instruments.md): several sites on one instrument.
- [Channels](../data/channels.md): recorded readings of an instrument.
- [Fixture file](../reference/fixture-file.md): every setting.
