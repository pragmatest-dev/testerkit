# stations/calibration
Checked: daebbc7a
Code:
- src/testerkit/instruments/lifecycle.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/execution/run_scope.py
- src/testerkit/models/instrument.py
- src/testerkit/pytest_plugin/run_instruments.py
Decisions: Y84, Y218
Claims:
- the problems, 30 days, UTC: src/testerkit/instruments/lifecycle.py, calibration_problems, check_calibration
- the driver's date: src/testerkit/instruments/lifecycle.py, read_reported_cal_due; src/testerkit/models/instrument.py, cal_due_iso, cal_source
- the policy: src/testerkit/execution/phase_policy.py, enforce_calibration; src/testerkit/pytest_plugin/run_instruments.py, _judge_calibration
- saved values: src/testerkit/execution/run_scope.py, instrument_cal_fields
Runs:
- simulated drivers: no asset, past due, due today, due soon, a driver date alone, two dates that differ, in development and with the policy
- instrument("dmm") past its date with the policy: passed with a warning
- an unused multimeter past its date with the policy: passed
- a fixture asset past its date: not judged, not saved
- the JSON report
- identity_source: none (no serial reported or pinned): the text on the page; src/testerkit/instruments/lifecycle.py, calibration_problems
- instruments_in_calibration is off by default in every phase: src/testerkit/models/project.py, PhasePolicy.setting, DEFAULT_ON
- instrument("dmm") past its date in a phase with the policy: a warning, passed
