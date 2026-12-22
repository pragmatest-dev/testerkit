# 8. Run it in production

On your desk, a missing serial number is a nuisance. On the line, it's a board nobody can trace. In this step we say what a production run must have. TesterKit asks the operator for a missing serial number, and refuses to start if an instrument is out of calibration.

## Say how the board is wired

Our tests ask for the meter and trust that it's on the output pin. The board sits in a test fixture that connects each pin to an instrument. A **fixture file** writes that wiring down. It has nothing to do with the pytest fixtures in `conftest.py`, although they share the name.

```yaml
# fixtures/power_board_fixture.yaml
name: "Power board fixture"
parts: [power_board]

connections:
  vin_supply: {uut_pin: VIN, instrument_role: psu}
  vout_measure: {uut_pin: VOUT, instrument_role: dmm}
```

Now a test can ask for a pin on the board, and get whatever is wired to it:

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

If you rewire the fixture, you change the file and not the tests. Every reading also records the pin and the instrument it came from.

## Say what production requires

```yaml
# testerkit.yaml
name: "power_board"
data_dir: "data"
default_sequence: power_board

phases:
  production:
    require:
      - unit_serial_recorded
      - instruments_in_calibration
      - measurements_linked_to_spec
      - verify_limit_configured
      - required_inputs_recorded
```

| Requirement | What it prevents |
|---|---|
| `unit_serial_recorded` | Results nobody can match to a board |
| `instruments_in_calibration` | Readings from an instrument that's overdue, or has no calibration record |
| `measurements_linked_to_spec` | Readings that check nothing in the spec |
| `verify_limit_configured` | A check with no limit |
| `required_inputs_recorded` | A run missing something you said to ask for, such as a lot number |

Two of these are checked while the run goes on: if a reading has no limit, or no link to the spec, its step doesn't pass.

## Commit, then run

A production result has to say exactly which version of the tests made it, so commit your work first:

```bash
git add -A
git commit -m "Power board production test"
```

```bash
pytest -v --test-phase=production --uut-serial PB-0001
```

```text
station:  bench_1   (the only station definition)
testerkit: requires unit_serial_recorded (testerkit.yaml:9)
testerkit: requires instruments_in_calibration (testerkit.yaml:10)
testerkit: requires measurements_linked_to_spec (testerkit.yaml:11)
testerkit: requires verify_limit_configured (testerkit.yaml:12)
testerkit: requires required_inputs_recorded (testerkit.yaml:13)
fixture:  power_board_fixture   (the only fixture that fits)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 20%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 40%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 60%]
sequences/power_board.yaml::input_current PASSED                         [ 80%]
sequences/power_board.yaml::power_off PASSED                             [100%]
5 passed in 0.22s
```

The start of the run lists every requirement in force and the line that asked for it.

Always give `--uut-serial` when nobody is at the bench. Without it, the run waits until someone types one. On a build server, where `CI` is set, it stops with an error.

## See it refuse

Set `cal_due` in `assets/bench_dmm.yaml` to a date in the past, commit, and run it again:

```bash
pytest -v --test-phase=production --uut-serial PB-0001
```

```text
! _pytest.outcomes.Exit: testerkit.yaml:10: requirement 'instruments_in_calibration' (testerkit.yaml:10): instruments are not in calibration:
  dmm: calibration past due (2026-06-01)
  Fix: record a calibration due date for each (an asset file; a date the driver reports is not a record), pin or report its serial, or remove the requirement from testerkit.yaml !
```

No test ran, so there's no result to argue about later. Put the date back and commit again.

> **Look for the word `development`.** If you have uncommitted changes, or files git doesn't know about, or you use mock instruments, the run still works. But it's saved as a `development` run and production's requirements aren't checked. The start of the run tells you why, unless you use `pytest -q`, which hides it.

## Next

Test a few boards, then [read the results](9-read-the-results.md).
