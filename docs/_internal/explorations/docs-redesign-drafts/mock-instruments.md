# Mock instruments

A mock stands in for an instrument and returns the values you choose, so you can run your tests without a bench.

That lets you write tests on a laptop, and check every change automatically before it reaches the line. A mock proves that your test runs. It says nothing about the unit.

## Run without a bench

```bash
pytest --mock-instruments
```

Every instrument in the [station file](../set-up-the-bench/stations.md) is replaced. One you create yourself in `conftest.py` isn't, so it still talks to real hardware. You choose what each one returns, in the station file:

```yaml
# stations/bench_1.yaml
name: "Bench 1"

instruments:
  psu:
    definition: tutorial_psu
    resource_name: "TCPIP::192.168.1.101::INSTR"
    mock_config: {measure_current: 0.12}
  dmm:
    definition: tutorial_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config: {measure_dc_voltage: 3.31}
```

The names under `mock_config` are the methods of your driver. A real run ignores them, so you can leave them in.

These runs are always saved as `development`, so they stay out of your production numbers.

> **Check the spelling.** A method you didn't list, or misspelled, returns nothing. The reading is then saved as [errored](outcomes.md), though pytest prints `PASSED`. A sequence stops there. Plain pytest carries on as if all was well. After changing `mock_config`, look at the run with `testerkit show`.

### Make the readings vary

A mock that always returns 3.31 can't show you what a chart or a yield figure will look like. Give it a spread, where `sigma` is the standard deviation:

```yaml
    mock_config:
      measure_dc_voltage: {nominal: 3.31, sigma: 0.02}
```

## Change a reading for one step

To see your test catch a bad board, you need a bad reading in one place. Set it on the step in your [sequence](sequences.md):

```yaml
# sequences/power_board.yaml
steps:
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    mocks:
      - {target: psu.measure_current, return_value: 0.5}
```

This works on a real bench too: everything else is measured and this one method is faked. Take it out when you're done, because it applies to every run of the sequence, production included.

## Replace one instrument

The electronic load is away for calibration and the rest of the bench is here. Mark its entry in the station file:

```yaml
  load:
    type: electronic_load
    mock: true
    mock_config: {measure_current: 1.0}
```

> **Never leave `mock: true` on a production bench.** The run is still saved as `production`, and nothing in the output says that an instrument was fake. With the meter mocked at 3.3 V, a board putting out 2.0 V passes.

## Pick the right one

| You want | Use | Saved as `production`? |
|---|---|---|
| No hardware at all | `--mock-instruments` | Never |
| One bad reading, to test the test | `mocks` on the step | **Yes**, if you ask for production |
| One instrument missing | `mock: true` on the role | **Yes**, if you ask for production |

## Good to know

- **To mock every run by default,** put `mock_instruments: true` in `testerkit.yaml`. `--no-mock-instruments` turns it off for one run, but anything marked `mock: true` stays fake.
- **A step's `mocks` replaces the whole list** set at the top of the sequence. A profile's `mocks` replaces the step's.
- **Mocks skip the identity and calibration checks,** because there's nothing to check.
