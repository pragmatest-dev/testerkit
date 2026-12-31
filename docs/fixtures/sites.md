# Sites

A site is a position for one unit on a [test fixture](fixtures.md), the hardware between the units and the instruments. A test fixture that holds two boards side by side has two sites, for example `left` and `right`.

With sites, one `pytest` command tests all units at the same time, and each unit gets its own result. The tests don't mention sites, so the same ones run for one unit or several. A test fixture for one unit doesn't need them.

## Site

You list the sites in the fixture file. This is from the [`12-parallel-sites` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/12-parallel-sites), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values:

```yaml
# fixtures/dual_site_bench.yaml
name: Dual-Site Bench Fixture
stations: [bench_dual]
connections:
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    instrument_terminal: hi
    uut_pin: TP_VOUT
    net: VOUT_3V3
  vin:
    instrument_role: psu
    instrument_channel: "1"
    instrument_terminal: hi
    uut_pin: TP_VIN
    net: VIN_5V
sites:
  - name: left
  - name: right
    connections:
      vout:
        instrument_channel: "2"
      vin:
        instrument_channel: "2"
```

`vout` and `vin` are [connections](connections.md), wires between a pin and an instrument. `dmm` and `psu` are instruments of the station `bench_dual`.

A site is known by its name and by its index, its place in the list. **The index starts at 0**, so `left` is site 0 and `right` is site 1. The name is optional, but it can't be a number, and no two sites can share one.

## Site differences

The `connections` at the top apply to every site. A site states only what differs. Here `right` changes the channels and keeps the pin and the instrument.

A site can also have a connection that the others don't. It then has to be complete, with a pin and an instrument. That also catches a misspelled name, here `vuot` (the path is shortened):

```text
fixtures/half.yaml: sites[1].connections.vuot: `vuot` is not one of the fixture's shared connections, so it must be complete on its own
  Fix: give it `uut_pin` (or `net`) and `instrument_role`, or move it under the top-level `connections:`
```

If the units are connected to the computer, each site can have its own `uut_resource_name`, the address of the unit there, such as `/dev/ttyUSB1`.

## Parallel runs

When the chosen fixture has several sites, TesterKit starts one pytest process for each. Every process runs all selected tests for its own unit and saves its own [run](../runs/runs.md). The runs belong to one [session](../data/sessions.md).

The sites don't wait for each other between tests. One waits only when it needs an instrument that another is using: see [Shared instruments](shared-instruments.md).

If you [end the sites with Ctrl-\\](../runs/stop-a-run.md#forced-end), they have 5 seconds to disconnect their instruments. `child_grace_seconds`, under `multi_site` in `testerkit.yaml`, changes that.

Each run is saved with the name and the index of its site. A test sees only the connections of its site, so it has to use [the channel from the connection](connections.md#connection-lookup), or all sites measure on the same one.

`--site right` tests only the unit at that site, in the `pytest` you started. This helps to find a fault at one position.

**Sites replace pytest-xdist,** a plugin that spreads tests over several processes. Its option `-n` is refused with several sites, because each of its processes would run every site again.

## Serials per site

`--uut-serial-numbers` gives each unit its serial number:

```text
--uut-serial-numbers left=SN001,right=SN002
```

An index works in place of a name, and `SN001,SN002` follows the order of the file. Every site needs a number. If the [policy](../profiles/policies.md) `require_uut_serial_number` applies and you give none, you are asked for each site before the tests start. [Unit identity](../runs/unit-identity.md#several-sites) has the details.

## Launch result

pytest counts sites in its last line, not tests:

```text
2 sites: 1 passed, 1 failed
```

[Terminal output](test-several-units.md#terminal-output) shows the lines above it. The exit code is 1 if any site didn't pass. Started from the browser or through the API, the launch as a whole has the most severe [outcome](../runs/outcomes.md) of its sites. Each run keeps its own, so a unit that passed is `passed` even if its neighbour failed.

## Related pages

- [Test several units at once](test-several-units.md): go from one unit to two.
- [Shared instruments](shared-instruments.md): one instrument for all sites.
- [Reservation](../stations/reservation.md): how a test keeps an instrument.
