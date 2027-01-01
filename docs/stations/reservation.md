# Reservation

A reservation keeps an instrument for one test until that test has finished. For example, two boards are tested side by side with one multimeter: while the first board's test uses it, the second board's test waits.

If two tests used one instrument at once, one could change its range, or switch its output off, while the other measures. You set up nothing for this. It has no effect while a single run with one board is the only user of the bench.

## Reservation example

A [fixture file](../fixtures/fixtures.md) describes how boards are wired to the instruments. This one has two [sites](../fixtures/sites.md), places for a board, called `left` and `right`:

```yaml
# fixtures/two_up.yaml
name: Two boards side by side
connections:
  vout:
    uut_pin: VOUT
    instrument_role: dmm
    instrument_channel: "101"
sites:
  - name: left
  - name: right
    connections:
      vout:
        instrument_channel: "102"
```

Both sites use `dmm`, a multimeter with a scanner card, each on its own channel. The test says nothing about sharing:

```python
# tests/test_board.py
V_OUT = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_output_voltage(pins, verify):
    vout = pins["VOUT"]
    reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
    verify("v_out", reading, limit=V_OUT, connection=vout)
```

`pins` is a fixture from TesterKit that gives the test the [connection](../fixtures/connections.md) at a pin of its own board, with the instrument wired to it. With a stand-in for the meter that takes 1.5 s for a reading, the sites start together and one waits for the other. `site[0]` is `left`, the first in the file:

```text
  site[0]: PASS  1 passed in 3.35s
  site[1]: PASS  1 passed in 2.03s
```

## Scope

A test reserves every instrument it takes, before its own setup starts, and gives them back after its teardown. It keeps them for all values of a [sweep](../tests/sweeps.md) and all [retries](../tests/retries.md).

"Takes" means an argument such as `dmm`, directly or through another fixture. `pins`, `routes` and `fixture_manager` take the instruments of all the site's connections.

`connections` and `context` take the instruments of what the step lists: the connections under `connections:`, or those of its [characteristics](../parts/characteristics.md) under `characteristics:`, from the step, a marker, a class or a profile. When nothing is listed, `connections` takes all the site's connections, and `context` none. `connections` also takes all of them when a listed name can't be read before the test, such as a `{param:}`. A skipped test reserves nothing.

A test that looks up a connection it didn't take before it started, with `connections["load"]` or `connections.for_characteristic("rail_3v3")`, reserves that one instrument when it uses it. It doesn't wait: if another run or site has it, the test is errored. To have it reserved before the test starts, which waits, take the instrument as an argument of the test, such as `eload`; the message names it. In a sequence, [`on_error`](../sequences/failures-and-errors.md) then decides whether the next steps run. An instrument that can't be connected at all stops the run, also when a connection looked it up.

**An instrument that a test gets with `instrument("dmm")` isn't reserved,** so another run can use it at the same time. Take it as an argument. `instrument` is a TesterKit fixture that connects a role by its name.

Between two tests, another test can use the instrument and change its settings. To keep it longer, name it in a [sequence](#sequence-reservation) or on a test class, with [`@pytest.mark.usefixtures("dmm")`](https://docs.pytest.org/en/stable/how-to/fixtures.html#use-fixtures-in-classes-and-modules-with-usefixtures). When sites share an instrument, some ways of taking it are refused before the run starts: see [Shared instruments](../fixtures/shared-instruments.md).

## Waiting

A test waits only before it starts, never in the middle. When it needs several instruments, it takes all of them or none, so two sites can't each hold one and wait for the other's.

A wait has no time limit and prints nothing, except [in a cleanup step](#sequence-reservation). A run that seems to hang before a test can be waiting for another run or a script. Ctrl-C ends the wait. If the program that holds the instrument is killed, the reservation ends with it. Its outputs stay as they were, so check them before the next run.

**A run connects and disconnects without a reservation.** A second run connects to its instruments when it starts, also while another run is measuring with them, and disconnects at its end. So don't reset the instrument, change its settings or switch its output off in `connect()` or `disconnect()`. Do it in the test.

## Sequence reservation

A [sequence](../sequences/sequences.md) is a file that lists tests to run in order. Here one test switches the supply on, the next one measures and the last one switches it off. `reserve` keeps the supply, `psu`, from before the first step until after the last:

```yaml
# sequences/rail.yaml
reserve: [psu]

steps:
  - name: supply_on
    test: tests/test_supply.py::test_supply_on
  - name: rail_voltage
    test: tests/test_supply.py::test_rail_voltage
cleanup:
  - name: supply_off
    test: tests/test_supply.py::test_supply_off
```

Here the supply is wired directly to the unit. `reserve` doesn't keep a route through a switch closed: [it opens at the latest after each step](../fixtures/routes.md#supply-through-a-switch), also while the supply is on.

Two runs of this sequence at the same time take turns with the supply. Without `reserve`, the first run can switch it off just before the second one measures.

**Reserve an instrument that a cleanup step switches off.** When the run is stopped or a step fails, another run that waits for the supply can get it before the cleanup step does. The output then stays on until that run lets go. With `reserve`, the supply is kept until the cleanup has ended. Without it, the waiting step says who has the supply (line breaks added):

```text
Cleanup step 'supply_off' waits for `psu`, which pid 4812 (station bench_01,
run 52df3ce2-5f46-43e6-9a48-83f4c9ad6df3, since 14:02:11Z) holds. Until then, what the step
switches off stays on. To keep `psu` until cleanup has ended, add it to `reserve:` at the top
of the sequence file you run.
```

TesterKit adds nothing to `reserve` by itself. A name that isn't in the station file is an error (the path is shortened):

```text
sequences/rail.yaml: reserve: `psux` is not a role of station 'bench_01'
  Fix: add `psux` to the station's instruments, or remove it from the sequence's `reserve:` (the station has: dmm, psu)
```

## Other programs

A reservation is seen by TesterKit programs that the same user account runs on one computer: test runs, and scripts that use [`connect()`](../runs/bench-sessions.md#reservation). It isn't seen by:

- **Another computer** that uses the same instrument.
- **Another user account** on the same computer.
- **Other software,** such as the manufacturer's, or a script that opens the instrument itself.

Between runs, an instrument is known by its `resource_name`, so [write it the same way everywhere](addresses.md#address-forms). A role without a `resource_name` isn't reserved against other runs, and neither is a [mock](mocks.md). An instrument defined in `conftest.py` isn't reserved at all.

## Related pages

- [Shared instruments](../fixtures/shared-instruments.md): one instrument for several boards.
- [Test several units at once](../fixtures/test-several-units.md): set up the sites.
- [Bench sessions](../runs/bench-sessions.md): reserve an instrument from a script.
