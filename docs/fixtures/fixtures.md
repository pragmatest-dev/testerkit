# Fixtures

A test fixture is the hardware between the unit under test (UUT) and the instruments, such as a board with spring pins or a set of cables. In TesterKit, it is described by a fixture file, which says which pin of the UUT is wired to which instrument.

With this file, a test can look up the instrument at a pin, or loop over the wired pins and have each reading saved with its pin. Without it, a test uses the instruments directly, and nothing in the results says where on the UUT the instrument was connected. You don't need one if that is enough.

## Pytest fixtures

pytest uses the same word for something else. A [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) is a function that prepares what a test needs, for example a connected multimeter. On these pages, "test fixture" is the hardware and "pytest fixture" is the function.

## Fixture file

Fixture files are in the project's `fixtures/` folder. The file name without `.yaml` is the name of the fixture. This one is from the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values:

```yaml
# fixtures/buck_3v3_bench.yaml
name: Buck 3.3 V Bench Fixture
description: Direct-wire bench fixture — PSU on VIN, DMM on VOUT.
parts: [buck_3v3]
connections:
  vin_source:
    uut_pin: TP_VIN
    net: VIN_5V
    instrument_role: psu
    instrument_channel: CH1
    instrument_terminal: hi
  vout_measure:
    uut_pin: TP_VOUT
    net: VOUT_3V3
    instrument_role: dmm
    instrument_channel: '1'
    instrument_terminal: hi
```

- `buck_3v3` is the [part](../parts/parts.md), the product that this test fixture is for, described in `parts/buck_3v3.yaml`.
- `vin_source` and `vout_measure` are [connections](connections.md), one for each wired pin. You choose their names.
- `TP_VIN` and `TP_VOUT` are [pins](../parts/pins.md) from the part file.
- `psu` and `dmm` are [roles](../stations/roles.md), the names of the instruments in the [station file](../stations/stations.md), which describes the bench.

The file describes a design. If you build it twice, both copies use the same file.

## Fixture need

A test needs a test fixture only when it asks for wiring: it looks up a pin with `pins` or a name with `connections`, or measures at the connections of its step. A test that only takes instruments such as `dmm` as arguments needs none. Neither does a [limit from the part file](../limits/spec-limits.md).

You name the fixture when you start the run, in the profile or in `testerkit.yaml`. If you don't, the only fixture that fits is used, but only if a test takes `pins` or `connections`, or its step names connections. **A step that only lists [characteristics](../parts/characteristics.md) doesn't choose a fixture,** so name one.

If several fit, the operator is asked which one is on the bench. In the `development` phase and in CI, nobody is asked and the run doesn't start. It doesn't start either if none fits. Here the project also has the file [`load_board`](#fixture-hardware):

```text
ERROR: fixture: more than one fixture fits this part and station: buck_3v3_bench, load_board
  Fix: pass --fixture-definition <id>, or set default_fixture in testerkit.yaml
```

[Run selection](../runs/run-selection.md) has the full order.

## Fixture compatibility

A fixture file says what it fits:

- **`parts`** lists the parts it can hold. Without it, any part is allowed.
- **`stations`** lists the benches it can be used on. Without it, any station is allowed.

You don't list the instruments it needs, because they follow from the connections. When a run starts, every pin has to be on the part and every role on the station. Otherwise no test runs:

```text
ERROR: fixture 'buck_3v3_bench' connection 'vout_measure': `instrument_role: dvm` is not a role of station 'bench_01' (its roles: dmm, psu)
  Fix: use one of the station's roles, or add the role to the station
```

## Fixture hardware

Most test fixtures are only wiring. A test fixture can also have a serial number, instruments or a controller.

**Serial number.** If you have several copies, each can have a serial number that is saved with the run: see [Fixture serial](wire-a-fixture.md#fixture-serial).

**Its own instruments.** An instrument belongs to the hardware that carries it. A load that is built into the test fixture is in the fixture file, so it comes along when the test fixture moves to another bench:

```yaml
# fixtures/load_board.yaml
name: Load board
serialized: true
instruments:
  load:
    type: electronic_load
    driver: drivers.bench.Load
    resource_name: "TCPIP0::192.168.1.110::inst0::INSTR"
connections:
  vout_load:
    uut_pin: TP_VOUT
    instrument_role: load
```

A test then takes `load` as an argument, like a role of the station. The settings are those of a [station's instruments](../stations/instruments.md). A name that the station already has is an error.

A test fixture with a controller, such as a pneumatic jig, can name its own `driver` and `resource_name` at the top of the file. A file with either kind of hardware can't have [sites](sites.md).

## Related pages

- [Connections](connections.md): what one connection says and how a test uses it.
- [Wire a fixture](wire-a-fixture.md): write the file and check it.
- [Sites](sites.md): one test fixture for several units.
- [A plain pytest test](../get-started/tutorial/plain-test.md): start without any of these files.
- [Fixture file](../reference/fixture-file.md): every setting.
