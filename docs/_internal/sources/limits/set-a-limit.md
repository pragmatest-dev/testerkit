# limits/set-a-limit
Checked: 9edc7f8b
Code:
- examples/02-verify
- examples/03-inline-limits
- examples/04-sequence
- examples/07-profiles
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/sequence.py
- src/testerkit/execution/profile_steps.py
Decisions: Y79
Claims:
- "No file can change a limit in the call": src/testerkit/execution/run_scope.py, _resolve_measurement_limit (issue 99)
- the marker, the step, the top of the sequence, the profile: configuration/setting-precedence
- a misspelled name on a step leaves the limit at the top, without a message: issue 98
Runs (copies of the examples, instruments simulated):
- test_rail_within_spec of examples 02 and 03: 3.31 V [passed], limit 3.2 to 3.4
- both rail.yaml files and tight.yaml, in a copy of example 04: the output on the page
- v_rial on the step over v_rail at the top: limit 3.2 to 3.4, no warning
- every file on the page with powered_psu, in copies of examples 02, 03 and 04: the output on the page
