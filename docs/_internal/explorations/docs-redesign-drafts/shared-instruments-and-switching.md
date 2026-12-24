# Shared instruments and switching

One good meter often serves two boards, or ten pins through relays. This page shows how TesterKit takes turns on it, and where that protection ends.

If two tests use one meter at the same time, one of them can read the other's board. The number looks normal, so a bad board can pass. TesterKit prevents this on one PC. If every site has its own instruments and nothing is switched, you don't need this page.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. The instruments and the relay card were simulated. The two-board timing and the opposite-order message are from an earlier version. What happens after a crash was read in the code, not run.

## Share a meter between two boards

A fixture that holds two boards has two places, or **sites**. Here both use the role `dmm`, on different channels. [Test several units at once](../build-tests/several-units.md#describe-the-sites) shows the files. The test itself says nothing about sharing:

```bash
pytest -v --uut-serials left=PB-0001,right=PB-0002
```

```text
fixture:  two_up   (the only fixture that fits)
  site[0]: PASS  1 passed in 2.42s
  site[1]: PASS  1 passed in 3.45s
========================== 2 sites: 2 passed in 5.69s ==========================
```

The simulated meter takes one second to read. The second site waited for the first, so it took a second longer.

## How long an instrument is kept

A test **reserves** every instrument it takes, before its pytest fixtures are set up, and gives them back after its cleanup. In between, nobody else can use them. That covers all values of a [sweep](../build-tests/sweeps.md) and all retries.

Between two tests, another site can use the instrument and change its range. To keep it for longer:

| Keep it for | Write |
|---|---|
| One test | Nothing, this is the default |
| All tests of a class | `@pytest.mark.usefixtures("dmm")` on the class ([pytest documentation](https://docs.pytest.org/en/stable/how-to/fixtures.html#use-fixtures-in-classes-and-modules-with-usefixtures)) |
| All steps of a sequence | `reserve: [dmm]` at the top of the sequence file |

```yaml
# sequences/rail.yaml
reserve: [dmm]

steps:
  - name: output_voltage
    test: tests/test_board.py::test_output_voltage
```

Keep it only as long as you must. The other sites are waiting. [Two boards in one chamber](../build-tests/several-units.md#two-boards-in-one-chamber) shows what goes wrong if you let go too early.

## What is refused

Some ways of sharing can't be made safe. These stop the run before any site starts, and the message says which test and how to fix it.

**A pytest fixture that keeps the instrument for a whole file or run.** Its [scope](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session) is `module`, `package` or `session`, so another site could use the instrument in the middle:

```text
Cannot start the run: the sites share the instruments dmm, and these fixtures take them
but live longer than a class:
  warm_dmm  (module-scoped fixture, takes `dmm`; used by 1 test: tests/a/test_mod.py::test_a)
Fix: give the fixture `scope="class"` and use it from a test class, or set it up in each
test (the default function scope).
```

**A test that asks for `instrument` or `instruments`.** They can reach anything, so TesterKit can't know what to reserve. Take the instruments by name: `def test_x(dmm, psu):`.

**Two places that take instruments in opposite order.** One class keeps `dmm` and its test takes `psu`, another keeps `psu` and its test takes `dmm`. Two sites could then wait for each other forever:

```text
Cannot start the run: these places keep and take instruments in opposite orders (...)
  the class `TestRail` keeps `TCPIP::192.168.1.100::INSTR` while the test
    `tests/c/test_order.py::TestRail::test_x` takes `TCPIP::192.168.1.101::INSTR`
  the class `TestLoad` keeps `TCPIP::192.168.1.101::INSTR` while the test
    `tests/c/test_order.py::TestLoad::test_y` takes `TCPIP::192.168.1.100::INSTR`
```

Let both classes keep both: `@pytest.mark.usefixtures("dmm", "psu")`. This is refused with a single board too, because a second run on the same PC would have the same problem.

## Reach more pins with a switch

With a relay card between the meter and the board, a connection gets a `route`: which relays to close.

```yaml
# fixtures/relay_bench.yaml
connections:
  vin_sense:
    uut_pin: VIN
    instrument_role: dmm
    route:
      switch_role: relays
      channels: ["101"]
      settling_ms: 10
  vout_sense:
    uut_pin: VOUT
    instrument_role: dmm
    route:
      switch_role: relays
      channels: ["102"]
      settling_ms: 10
```

The card is a role in the station file, with `type: switch`. Its driver needs three methods. The channel names are your card's own:

```python
# drivers/bench.py (inside class Relays)
    def close_channels(self, channels: list[str]) -> None: ...
    def open_channels(self, channels: list[str]) -> None: ...
    def open_all(self) -> None: ...
```

A test asks for the pin. The relays close at the first use, and open when the test ends. Here the driver prints what it does:

```python
# tests/test_relay.py
def test_vout(pins, measure):
    measure("v_out", pins["VOUT"].measure_dc_voltage())
```

```text
tests/test_relay.py::test_vout closed ['102']
PASSED
opened ['102']
```

### Two pins in one test

The first route stays closed until the test ends, so a second one to the same meter is refused. Otherwise both pins would be joined through the relays:

```text
RouteConflictError: Cannot activate route for 'vin_sense': instrument channel (dmm, None)
is already routed to 'vout_sense'
```

Open each route yourself with `routes`:

```python
def test_both(dmm, routes, measure):
    with routes.for_pin("VOUT"):
        measure("v_out", dmm.measure_dc_voltage())
    with routes.for_pin("VIN"):
        measure("v_in", dmm.measure_dc_voltage())
```

## Good to know

- **The protection covers one PC.** Two PCs that use the same meter or relay card don't see each other. Give each PC its own, or make sure only one runs at a time.
- **Only TesterKit takes turns.** Somebody at the front panel, the vendor's program or a script that talks to the meter directly can change it in the middle of a test, and nothing warns you.
- **Two separate runs on one PC take turns too.** The second one starts its step when the first one's step is over.
- **A wait has no time limit, and says nothing.** A run that seems to hang before a test may be waiting for another run. Stopping it is safe.
- **Relays you close yourself aren't checked.** A `close_channels` call in a test goes straight to the card. Use a route.
- **Give the card `type: switch`.** With another type its routes still work, but the protections for a switch don't apply, and nothing says so.
- **After a crash, relays can stay closed.** The next run that uses the card opens the ones the crashed run left. It opens only those, never the whole card, because another run may be using the rest.
- **Two roles with one address count as one instrument.** Use one role name for it anyway.

To set up and run several sites, see [Test several units at once](../build-tests/several-units.md).
