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

## Closing a route

Closing a route makes the connection: the relays close, and the instrument reaches the pin. **TesterKit closes a route only where your test says so.** `routes`, an argument from TesterKit, closes the route to a pin for as long as a `with` block lasts:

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

Inside the block, `dmm` and the connection's `instrument`, such as `pins["VOUT"].instrument`, are the same meter. `routes.close("vout")` and `routes.open("vout")` do the same without a block, by connection name. A block inside another one for the same pin leaves the route closed until the outer block ends. If closing fails, TesterKit tries once to open the channels again; if that fails too, the error says that the relay may still be closed.

## Route not closed

Taking a routed connection's `instrument` moves no relay. Using it while the route isn't closed is an error, and nothing reaches the instrument:

```text
RouteNotClosedError: step 'test_rails': dmm was not called: the route to VOUT is not closed (connection `vout` in fixtures/switched.yaml).
If an output on this route is on, switch it off first with the instrument itself (`dmm`). Then take `routes` as an argument of the test and write:
    with routes.for_pin("VOUT"):
```

Saving a reading for such a connection is an error too, also when it was taken from `dmm` in a loop over `connections`, or after the `with` block ended. This is so for `verify` and `measure` with a `connection` or inside such a loop, and for `observe` inside one. The value is saved, and the step ends `errored`.

**A reading without a connection is not checked.** Outside a loop, `dmm` with no route closed reads an open input, and `measure("v_out", ...)` saves the value with no pin.

A route also counts as closed when the test closed its channels with the switch's `close_channels`. If the test calls any other method of the switch, also one that only reads, or sets a property of it, TesterKit forgets which channels are closed. What is closed afterwards through `routes` or `close_channels` is known again. For the other channels it can't tell until the switch's `open_all`: it gives no error, only one warning for the switch in that test.

**A channel that couldn't be opened stops the switch.** Before it closes a route, TesterKit tries again to open what was left closed; while that fails, no route closes on the switch, and the error names the channels.

**A part of a driver taken inside the block isn't checked afterwards.** After `ch = pins["VOUT"].instrument.ch_1`, a call such as `ch.measure()` reaches the instrument also when the route is open again. Take it inside each block.

**Switch outputs off through the instrument itself,** such as `psu`, not through a connection's `instrument`: in a cleanup the route is no longer closed, so the connection's instrument is refused, and closing the route there would close the relay onto a live supply. A call through `psu` is not checked.

## Supply through a switch

**Don't switch a supply that must stay on over several tests through a route. Wire it directly to the pin.** A route opens when its `with` block ends, and at the latest at the end of the test. Each step of a [sequence](../sequences/sequences.md) counts as a test, also a setup or cleanup step, and so does each value of a [sweep](../tests/sweeps.md) and each attempt of a retry.

A setup step that closes a route and switches the supply on leaves the supply on when the relay opens, under load. The next step measures a board without power, and a limit such as "at most 0.1 V" passes.

The same happens when a [class-scoped fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session) switches the supply on: from the second test of the class, the board has no power. `reserve` in a sequence doesn't change it: it keeps the instrument, not the route.

If the supply has to go through the switch, switch it on and off inside one `with` block, with the switch-off in a `finally`, so that it also runs after a failure.

## Route ownership

**A closed route belongs to the run that closed it.** Each run opens only its own routes, because opening all channels could cut the power of a unit at another [site](sites.md), a position on the same test fixture.

A test that takes `routes` or `pins` [reserves](../stations/reservation.md) the instruments and switch channels of all its site's connections before it starts. A test that takes `connections` reserves those of what its step lists, or all of them when it lists nothing. Another run that needs one of them waits until the test has finished. Sites with their own channels can use the switch at the same time, but they still take turns with a shared multimeter.

This works between runs of one user on one computer, if the switch has a `resource_name` in the station file. In any other case, two runs can operate the switch at the same time. Don't start them together. For a run whose fixture doesn't route through the switch, this protection, and opening what a killed run left closed, also need `type: switch` in the station file.

A class-scoped fixture keeps its channels of a switch for all tests of the class. If one of those tests takes the whole switch, the class keeps the whole switch from its first test, so other runs may wait longer.

A route opens when its `with` block ends, or else at the end of the test, also after a failure. **If the program is killed, the relays stay as they are.** Switch off the supplies by hand before you touch the unit. If the switch has a `resource_name`, the next run that uses it opens the channels that were left closed before its first test. If one can't be opened, the run stops and names the file that records it; check the relays by hand, then delete that file. Without a `resource_name`, they stay closed.

A run that doesn't use the switch leaves them as they are. Put the signals in a known state in a [setup step](../sequences/setup-and-cleanup.md) before testing starts:

```python
# tests/test_safe_state.py
def test_safe_state(scanner, psu):
    psu.disable_output()
    scanner.open_all()
```

`scanner` is the switch's role in the station file. Its `open_all()` opens every channel; `routes.open_all()` opens only the routes that this run closed.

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
