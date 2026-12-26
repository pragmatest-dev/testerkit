# limits/measurement-confidence
Checked: 9edc7f8b
Code:
- src/testerkit/execution/verify.py
- src/testerkit/models/capability.py
- src/testerkit/instruments/lifecycle.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/ui/pages/explore_model.py
Decisions: Y28, Y82
Claims:
- only the number is compared: src/testerkit/execution/verify.py, _compute_outcome
- pct_reading: src/testerkit/models/capability.py, AccuracySpec.total_uncertainty
- the pin and the connection are saved: src/testerkit/execution/run_scope.py, _auto_traceability
- past due or not recorded: src/testerkit/instruments/lifecycle.py, calibration_problems, check_calibration; src/testerkit/execution/phase_policy.py, enforce_calibration
- stations by hostname: src/testerkit/ui/pages/explore_model.py, GROUP_BY_LABELS and the station_hostname field
- bands_covered reads the instrument's accuracy bands: src/testerkit/matching/service.py, band_findings
Runs:
- 3.330 with 3.3 and 1 %: passed, 3.267 to 3.333; with guardband_pct 50: the failure on the page
- a real driver without a calibration record: ConfigWarning, dmm: no calibration record
Calculations: 0.5 % of 3.330 V is 16.65 mV; 1 A through 40 mOhm is 40 mV
