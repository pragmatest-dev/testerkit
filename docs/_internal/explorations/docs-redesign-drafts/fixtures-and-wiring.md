# Fixtures and wiring

A fixture file says which instrument is connected to which pin of the board.

Without it, that knowledge is in people's heads and in your tests: "the meter is on the output, channel 2". Rewire the bench and the tests measure the wrong pin without an error. With it, a test asks for `VOUT`, and you change one file when the wires move.

You don't need one if each instrument is always on one pin and you test one board at a time.

**The word means two things.** This page is about the **test fixture**: the box or bed of nails that holds the board. A **pytest fixture** is a Python function that prepares something for a test ([the pytest you need](../get-started/the-pytest-you-need.md)). They share only the name. We write *fixture file* for the first and *pytest fixture* for the second.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. The instruments were simulated. The part file here has only pins; its page waits for the part shape. The relay and connection examples were not run again.

## Write the wiring down

The pins come from the part file:

```yaml
# parts/power_board.yaml
name: "Power board"

pins:
  VIN: {designator: "J1.1", type: power}
  VOUT: {designator: "J1.3", type: signal}
```

The fixture file joins each pin to a role of the [station](stations.md):

```yaml
# fixtures/power_board_bench.yaml
name: "Power board on bench 1"
parts: [power_board]

connections:
  vin:
    uut_pin: VIN
    instrument_role: psu
  vout:
    uut_pin: VOUT
    instrument_role: dmm
    instrument_channel: "1"
```

| Key | Says |
|---|---|
| `uut_pin` | The pin, by its name in the part file |
| `instrument_role` | The instrument, by its role in the station file |
| `instrument_channel` | Which input or output of that instrument, if it has several |
| `parts`, `stations` | Which boards and benches this fixture is for. Leave out for any |

## Ask for a pin

`pins` is a pytest fixture that comes with TesterKit. `pins["VOUT"]` gives you the instrument on that pin:

```python
# tests/test_power_board.py
def test_output_voltage(pins, verify):
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()
    channel = pins.channel("VOUT")
    volts = pins["VOUT"].measure_dc_voltage(channel)
    verify("v_rail", volts, limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

```bash
pytest -v --uut-serial PB-0001
```

```text
fixture:  power_board_bench   (the only fixture that fits)

tests/test_power_board.py::test_output_voltage PASSED                    [100%]
```

> **Pass the channel yourself.** `pins["VOUT"]` picks the instrument, not its channel. Leave `pins.channel("VOUT")` out and the driver measures its default channel. No error tells you, and the result can still be saved with the channel from the file.

## Get the wiring wrong

A role that isn't on this bench, or a pin the part doesn't have, stops the run before anything connects:

```text
ERROR: fixture: step 'tests/test_power_board.py::test_output_voltage' needs a fixture and
none fits the part and the station (fixtures found: power_board_bench: `instrument_role:
meter` is not a role of station 'bench_1' (its roles: dmm, psu))
```

`testerkit validate` finds the same mistakes without running a test:

```text
fixtures/power_board_bench.yaml: fixture 'power_board_bench' connection 'vout':
`uut_pin: VOUTT` is not a pin of part 'power_board' (its pins: VIN, VOUT)
```

What it can't find is a file that's correct and doesn't match the wires, or [what the wires do to the reading](../fundamentals/how-far-to-trust-a-result.md#where-the-reading-is-taken). Measure one known board whenever the wiring changes.

## Choose the fixture

A fixture is needed only when a test uses `pins` or a connection. TesterKit then takes the first of these that applies:

1. The one you name: `pytest --fixture power_board_bench`
2. The `fixture` in the [profile](../build-tests/profiles.md)
3. The `default_fixture` in `testerkit.yaml`
4. The only one that fits this part and this station

[How each file is picked](../run-and-operate/run-tests.md#how-each-file-is-picked) has the full order, for the other files too.

## Measure every pin in one test

Several outputs with the same check don't need several tests. Name the connections, and go through them:

```python
import pytest


@pytest.mark.testerkit_connections(["vout", "vaux"])
def test_rails(connections, dmm, measure):
    for connection in connections:
        measure(f"{connection.name}_v", dmm.measure_dc_voltage(connection.instrument_channel))
```

Every reading taken inside this loop is saved with its pin, instrument and channel. A step in a [sequence](../build-tests/sequences.md) can say `connections: [vout, vaux]` in place of the marker.

## Go through a relay

If one meter reaches several pins through relays, the connection says which ones to close. See [Shared instruments and switching](shared-instruments-and-switching.md#reach-more-pins-with-a-switch).

## Hold several boards

A fixture with places for several boards lists them under `sites`, and each one states only what differs. See [Test several units at once](../build-tests/several-units.md#describe-the-sites).

## Good to know

- **Two connections on one pin need a `function`,** such as `dc_voltage` and `ac_voltage`. Otherwise TesterKit can't tell which one `pins["VOUT"]` means, and refuses the file.
- **Using `pins` saves the pin only in some cases.** The pin is saved with a reading in the `connections` loop, or when the reading has the name of a characteristic in the part file. In the first example, `v_rail` is saved without its pin.
- **`testerkit fixture check power_board_bench` checks the file, not the wires.** It says `wiring: fits station bench_1`.
- **A fixture can have a serial number.** Two copies of one fixture wear differently. Record each in `assets/` with `fixture: power_board_bench`, and name it with `--fixture-serial`.
- **Some fixtures have electronics of their own,** such as a relay board or an ID chip. List them under `instruments:` in the fixture file. Start without: most fixtures are only wires.

Every key is in the [configuration reference](../reference/configuration.md).
