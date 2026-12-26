# limits/tolerances
Checked: 9edc7f8b
Code:
- src/testerkit/models/test_config.py
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/limits.py
Decisions: Y22
Claims:
- the ends from nominal and tolerance, the size of a negative nominal, tolerance_pct first: src/testerkit/execution/sidecar.py, _window_limit
- no tolerance in a call: src/testerkit/models/test_config.py, Limit, extra forbid (issue 159)
- without nominal, the characteristic: src/testerkit/execution/sidecar.py, _resolve_single; without a part it returns None, so the reading is not judged: resolve_limit_config; src/testerkit/execution/verify.py, _record_unjudged (related to issue 85)
- the unit of tolerance_abs: src/testerkit/execution/sidecar.py, _window_limit (no conversion, issue 91)
- a reading at a calculated end can fail: src/testerkit/execution/sidecar.py, _window_limit, floating-point result of nominal + delta. No issue yet
- low or high with a tolerance: src/testerkit/models/test_config.py, MeasurementLimitConfig._check_limit_shape
- impossible tolerances, such as a negative one, are accepted: issue 86, not on the page
- a tolerance with neither nominal nor characteristic is an error when the project has a part: src/testerkit/execution/sidecar.py, _resolve_single
- validate and the sequence editor warn where the run would refuse it: src/testerkit/execution/sequence.py, _check_bare_tolerance (tests/test_config/test_sequence_models.py, TestBareTolerance; tests/test_ui/test_editor_sequences.py)
Runs (copies of the examples, instruments simulated):
- a negative tolerance and both tolerances in a sequence: testerkit validate refuses them
- 3.3 with 2 %: 3.234 to 3.366 in testerkit show; 3.31 passes, 3.41 and 3.366 fail, 3.234 passes
- 3.3 with 0.05: 3.25 to 3.35; 3.35 fails for the same rounding
- -12 with 5 %, 0 with 2 %, both tolerances: as on the page
- {tolerance_pct: 2} in a profile, project without a part: 3.31 [done], with a warning
- tolerance_pct in a call: Extra inputs are not permitted
- {tolerance_pct: 2} in a project with a part: the step errored
