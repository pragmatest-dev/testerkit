# limits/vary-a-limit
Checked: 9edc7f8b
Code:
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/limits.py
- src/testerkit/execution/sequence.py
- src/testerkit/cli/validate.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/matching/service.py
Decisions: Y207, Y164
Claims:
- LE takes the value of a part band as the upper end: src/testerkit/execution/limits.py, _calculate_bounds
- without the entry the value has to be met exactly: src/testerkit/execution/limits.py, _calculate_bounds
- validate compares the planned values of the sweep: src/testerkit/execution/sequence.py, check_when_names
- a gap in a part is found at the reading: src/testerkit/execution/limits.py, derive_limit, band_gap_error
- bands_covered compares instruments with the part: src/testerkit/pytest_plugin/phase_check.py, _band_problems; src/testerkit/matching/service.py, band_findings
Runs (the example project of limits/vary-a-limit, instruments simulated):
- every file on the page, as written: the output on the page
- the coverage sweep without 105: 4 passed, validate OK
- the part file without the limits entry: both readings failed
- the part file with 105 in the sweep: validate OK, the reading at 105 errored
- the files on the page again after the shortened coverage sweep: as on the page
