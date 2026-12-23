# 8. Run it in production

On your desk, a missing serial number is a nuisance. On the line, it's a board nobody can trace. In this step we say which runs count as production. TesterKit then refuses to start one that breaks the rules.

> **Draft note, remove before publishing.** Outputs come from an unfinished build of the phases design (`build/docs-check-phases`, `8f47be99`, run 2026-12-23), trimmed to the lines that matter. WAITS: phases. This page must not go out before that build is in main.

## Say how the board is wired

Our tests ask for the meter and trust that it's on the output pin. The board sits in a test fixture that connects each pin to an instrument. A **fixture file** writes that wiring down. It has nothing to do with the [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) in `conftest.py`, although they share the name.

```yaml
# fixtures/power_board_fixture.yaml
name: "Power board fixture"
parts: [power_board]

connections:
  vin_supply: {uut_pin: VIN, instrument_role: psu}
  vout_measure: {uut_pin: VOUT, instrument_role: dmm}
```

Now a test can ask for a pin on the board, and get whatever is wired to it. `pins` comes from TesterKit:

```python
# tests/test_power_board.py
def test_output_voltage(vin, pins, verify):
    pins["VIN"].set_voltage(vin)
    pins["VIN"].enable_output()
    verify("output_voltage", pins["VOUT"].measure_dc_voltage())


def test_input_current(pins, verify):
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()
    verify("input_current", pins["VIN"].measure_current())
```

If you rewire the fixture, you change the file and not the tests.

## Say what production means

Every run belongs to a **phase**. Until now ours were all `development`, which has no rules. Name a second phase in `testerkit.yaml`:

```yaml
# testerkit.yaml
name: "power_board"
data_dir: "data"
default_sequence: power_board

phases:
  production:
    instruments_in_calibration: true
```

A new phase starts with five rules, and we added a sixth. A production run now needs:

| Rule | What it prevents |
|---|---|
| A serial number | Results nobody can match to a board |
| A limit for every `verify` | A check that checks nothing |
| Committed test files | Results from a version of the test nobody can find again |
| Every step | A board that passes because the step it fails was left out |
| An answer to everything you said to ask for | A missing lot number, for example. We ask for nothing yet |
| Instruments in calibration (ours) | Readings nobody can trust |

Mock instruments are always refused. [Phases](../fundamentals/phases.md) has the whole list.

Then make a **profile**, a named way to run the sequence. This one asks for the new phase, so nobody on the line has to remember it:

```yaml
# profiles/line.yaml
description: Production line
sequence: power_board
test_phase: production
```

## Commit it, then rehearse

Commit your work, so that each result can name [the exact version of the tests](../run-and-operate/traceability.md#what-is-saved-with-each-run) that made it:

```bash
git add -A
git commit -m "Power board production test"
```

If git says `not a git repository`, run `git init` first.

A rehearsal follows production's rules but doesn't count, so we find out what we forgot:

```bash
pytest -v --test-profile line --uut-serial PB-0001 --rehearse
```

```text
testerkit: Rehearsal of production, saved as development
5 passed in 0.29s
```

## Run it for real

The same line without `--rehearse`:

```bash
pytest -v --test-profile line --uut-serial PB-0001
```

```text
profile:  line   (--test-profile)
station:  bench_1   (the only station definition)
sequence:  power_board   (from profile line)
testerkit: phase 'production'
testerkit: requires verify_limit_configured (built in)
testerkit: requires unit_serial_recorded (built in)
testerkit: requires required_inputs_recorded (built in)
testerkit: requires files_committed (built in)
testerkit: requires all_steps_selected (built in)
testerkit: requires instruments_in_calibration (testerkit.yaml:8)
fixture:  power_board_fixture   (the only fixture that fits)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 20%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 40%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 60%]
sequences/power_board.yaml::input_current PASSED                         [ 80%]
sequences/power_board.yaml::power_off PASSED                             [100%]
testerkit: phase 'production'
5 passed in 0.33s
```

The start lists each rule and where it comes from: `built in`, or a line in our file.

An operator can leave the serial number out and scan it when asked:

```text
[Prompt] Serial number of the unit under test
Enter value:
```

If nobody is at the bench, always give `--uut-serial`. Otherwise the run waits for an answer.

## See it refuse

Set `cal_due` in `assets/bench_dmm.yaml` to `2026-06-01`, and run it again:

```text
  - requirement 'files_committed' (built in): the test files are not committed: assets/bench_dmm.yaml is changed.
    Fix: commit them, or set `files_committed: false` under phases.production in testerkit.yaml
no tests ran in 0.09s
```

Calibration dates are part of the evidence too, so that change has to be committed. Do that and run once more:

```text
requirement 'instruments_in_calibration' (testerkit.yaml:8): instruments are not in calibration:
  dmm: calibration past due (2026-06-01)
```

No step ran, so there's no doubtful result to argue about later. Put the date back to `2027-12-01` and commit again.

A run is saved in the phase it asked for, or it doesn't start. It's never quietly saved as something else.

## Next

[Production runs](../run-and-operate/production-runs.md) has the checklist for a real line. We'll test a few more boards and [read the results](9-read-the-results.md).
