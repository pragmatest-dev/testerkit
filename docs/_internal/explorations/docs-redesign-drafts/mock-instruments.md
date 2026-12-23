# Mock instruments

A mock stands in for an instrument and returns the values you choose, so you can run your tests without a bench.

That lets you write tests on a laptop, and check every change automatically before it reaches the line. A mock proves that your test runs. It says nothing about the unit, so a run with a mock only starts in the `development` [phase](../fundamentals/phases.md), where results don't count.

> **Draft note, remove before publishing.** Outputs come from an unfinished build of the phases design (`build/docs-check-phases`, `3efd4f37` plus uncommitted work, run 2026-12-23), trimmed to the lines that matter.

## Run without a bench

```bash
pytest -v --mock-instruments
```

```text
testerkit: phase 'development'
sequences/power_board.yaml::rail PASSED                                  [ 50%]
sequences/power_board.yaml::input_current PASSED                         [100%]
2 passed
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

Only a method your test reads from needs a value. Setting a voltage on a mock does nothing, and that's fine.

> **Check the spelling.** A reading from a method you didn't list, or misspelled, comes back empty. It is saved as [errored](../fundamentals/outcomes.md), though pytest prints `PASSED`. A sequence stops there. Plain pytest carries on as if all was well. After changing `mock_config`, look at the run with `testerkit show`.

### Make the readings vary

A mock that always returns 3.31 can't show you what a chart or a yield figure will look like. Give it a spread, where `sigma` is the standard deviation:

```yaml
    mock_config:
      measure_dc_voltage: {nominal: 3.31, sigma: 0.02}
```

## Change a reading for one step

A test that has never failed hasn't shown that it can. To see it catch a bad board, fake one bad reading on the step in your [sequence](sequences.md):

```yaml
# sequences/power_board.yaml
steps:
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {high: 0.3, unit: A}
    mocks:
      - {target: psu.measure_current, return_value: 0.5}
```

```text
sequences/power_board.yaml::input_current FAILED                         [100%]
LimitFailure: i_in = 0.5 A fails limit i_in ≤ 0.3 A
```

The station file gives the everyday reading, and a step's `mocks` overrides it for that step. This works on a real bench too: everything else is measured, and this one method is faked.

> **Check that the step fails.** If it still passes, look at the spelling of the method first. With `--mock-instruments`, a wrong name is ignored.

## Replace one instrument

The electronic load is away for calibration and the rest of the bench is here. Mark its entry in the station file:

```yaml
  load:
    type: electronic_load
    mock: true
    mock_config: {measure_current: 1.0}
```

## Pick the right one

| You want | Use |
|---|---|
| No hardware at all | `--mock-instruments` |
| One bad reading, to test the test | `mocks` on the step |
| One instrument missing | `mock: true` on its entry in the station file |

None of them starts outside `development`.

## A production run refuses mocks

Say the meter was left on `mock: true` after a repair:

```bash
pytest -v --test-profile line --uut-serial PB-0002
```

```text
ERROR: phase 'production': the run does not start:
  - mocked in station 'bench_1': dmm. Fix: remove `mock: true` from those roles,
    or use a station with the real instruments
```

With the meter faked at 3.31 V, a board putting out 2.0 V would pass. No setting turns this off.

To run a production profile with mocks, on a laptop for example, add `--test-phase development`. The profile's limits and steps apply, and the run is saved as `development`. [`--rehearse`](../fundamentals/phases.md#try-a-production-run-without-it-counting) won't do: it needs the real hardware.

If a sequence has `mocks` you want to keep, clear them in the production profile with `mocks: []` on that step.

## Good to know

- **Mocks for the whole run can be switched on in four places.** The first that says anything wins: `--mock-instruments` or `--no-mock-instruments`, the `TESTERKIT_MOCK_INSTRUMENTS` environment variable, `mock_instruments` in the profile, `mock_instruments` in `testerkit.yaml`. An instrument marked `mock: true` stays fake even with `--no-mock-instruments`.
- **A step's `mocks` replaces the whole list** set at the top of the sequence. A profile's `mocks` replaces the step's.
- **Mocks skip the identity and calibration checks,** because there's nothing to check.
- **A mock doesn't test your driver.** It takes the driver's place, so none of the driver's code runs. Test a driver on the instrument itself.
- **A fake you write in Python isn't seen.** pytest has its own way to replace code during a test, [`monkeypatch`](https://docs.pytest.org/en/stable/how-to/monkeypatch.html). TesterKit can't tell that a value came from it, so nothing stops a production run. Use `mocks` instead.
