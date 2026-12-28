# limits/guardbands
Checked: 9edc7f8b
Code:
- src/testerkit/models/test_config.py
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/limits.py
- src/testerkit/models/project.py
Decisions: Y28, Y82, Y290
Claims:
- the calculation for two ends and for one, percentage and amount: src/testerkit/execution/limits.py, _apply_guardband; Y290
- refused margins: src/testerkit/models/test_config.py, _check_values; limits.py, empty_guardband_error
- the table rows: tests/test_execution/test_limit_guardband.py
- the percentage is not checked: src/testerkit/models/test_config.py, MeasurementLimitConfig.guardband_pct (issue 86)
- not in a call: src/testerkit/models/test_config.py, Limit, extra forbid (issue 159)
- "margins are sized per measurement, and one percentage for a phase fits none of them": Y82; no such setting: src/testerkit/models/project.py, _RETIRED_PHASE_KEYS
- a band does not inherit it: src/testerkit/execution/sidecar.py, _inherit (issue 90)
- only the tightened limit is saved: src/testerkit/execution/sidecar.py, _window_limit returns the new ends; no guardband field under src/testerkit/data
- no limit is tightened by itself: src/testerkit/execution/limits.py, derive_limit (guardband_pct 0); every use of _apply_guardband takes the entry's own guardband_pct
Runs (copies of the examples, instruments simulated):
- guardband_pct 150 on a two-sided limit: testerkit validate refuses it
- 3.3, 2 %, guardband 10: 3.2406 to 3.3594; 3.31 passes, 3.362 fails with the message on the page
- 3.2 to 3.4 with 10: 3.21 to 3.39; the tolerance with LE: 3.0294
- 150 and -10: as on the page
- bands beside guardband_pct: the band keeps its own ends; guardband_pct in the band: applied
- characteristic rail_3v3, 2 %, guardband 10: 3.2406 to 3.3594; characteristic alone with accuracy absolute 0.05 and guardband 10: 3.255 to 3.345
