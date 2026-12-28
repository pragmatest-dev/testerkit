# Shared instruments

A shared instrument is one that several [sites](sites.md), the positions for units on a test fixture, use in the same launch. For example, two boards are tested side by side, and one multimeter with two channels measures both.

You don't need an instrument for each site, and a test that takes its instruments as arguments needs no change: TesterKit connects a shared instrument once, and the sites take turns.

## Shared instrument

An instrument is shared when the connections of more than one site name it. This is a shortened file from the [`12-parallel-sites` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/12-parallel-sites), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values:

```yaml
# fixtures/dual_site_bench.yaml
name: Dual-Site Bench Fixture
connections:
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: TP_VOUT
sites:
  - name: left
  - name: right
    connections:
      vout:
        instrument_channel: "2"
```

`dmm` is the [role](../stations/roles.md) of the multimeter, its name in the station file. Both sites use it, `left` on channel 1 and `right` on channel 2.

**List a connection for every instrument that several sites use.** One that a test only takes as an argument, such as `psu` without a connection, isn't treated as shared. Each site then connects to it separately. Without a `resource_name` in the station file, the sites also don't take turns, so one site can change or switch off the supply while another is measuring.

## Shared access

The `pytest` you started connects each shared instrument and disconnects it at the end. The sites reach it through that process. So an instrument that can be connected to only once at a time works with any number of sites.

In the test, a shared instrument is used like any other: `dmm.measure_dc_voltage(connection.instrument_channel)`. An instrument that only one site uses is connected by that site.

With mocks, each site has its own, and the sites still take turns.

## Instrument reservation

A test [reserves](../stations/reservation.md) the shared instruments it takes before it starts, and keeps them until it has finished. The other site's test waits. These are the calls of two sites whose readings take 0.6 s:

```text
 0.00  connect
 1.15  channel 1: start
 1.75  channel 1: end
 1.78  channel 2: start
 2.38  channel 2: end
 2.91  disconnect
```

A test waits only before it starts, so TesterKit has to know beforehand what it takes. A test that asks for an instrument by name while it runs is refused when sites share instruments, and so is the whole start:

```text
Cannot start the run: the sites share the instruments dmm, and these tests take `instrument` or `instruments`:
  tests/test_s.py::test_byname  (takes `instrument`)
```

Take the instrument as an argument instead, as in `def test_rail(dmm):`.

A [pytest fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session) of your own, a function that prepares something for tests, is also refused if it takes a shared instrument and has the scope `module`, `package` or `session`. It would hold the instrument between tests, while another site changes its settings. Give it the scope `class`, or none.

**Between two tests, another site can use the instrument.** If one step switches a shared supply on and a later one relies on it, name the supply in the [`reserve`](../stations/reservation.md#sequence-reservation) of the sequence. Wire it directly: [a route opens after each step](routes.md#supply-through-a-switch).

## Identity check

A shared instrument gets the same [identity check](../stations/identity-checks.md) as any other. If the wrong model answers, no site runs a test, and each says why:

```text
[site:0] ERROR: dmm: the instrument at 'SIM::DMM' is not the one the role declares (model: expected 'M100', found 'M200'). Fix: point the role's resource_name at the right instrument, or correct the definition's model / the role's serial_number.
```

## Related pages

- [Routes](routes.md): share an instrument through a switch.
- [Test several units at once](test-several-units.md): set up two sites.
- [Bench sessions](../runs/bench-sessions.md): use an instrument from a script.
