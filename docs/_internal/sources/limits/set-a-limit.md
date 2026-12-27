# limits/set-a-limit
Checked: d23454b9
Code:
- examples/02-verify
- examples/03-inline-limits
- examples/04-sequence
- examples/07-profiles
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/sequence.py
- src/testerkit/execution/profile_steps.py
- src/testerkit/pytest_plugin/unused_limits.py
Decisions: Y79, Y288
Claims:
- "The limit in the call is a default": src/testerkit/execution/verify.py, _perform_verify (get_file_limits); Y289
- the marker, the step, the top of the sequence, the profile: configuration/setting-precedence
- "Unused limit": src/testerkit/pytest_plugin/unused_limits.py, end_item; hooks.py, _watch_step_limits (step limits, not the top or markers); verify.py, note_asked; Y288
Runs (copies of the examples, instruments simulated):
- test_rail_within_spec of examples 02 and 03: 3.31 V [passed], limit 3.2 to 3.4
- both rail.yaml files and tight.yaml, in a copy of example 04: the output on the page
- v_rial on the step over v_rail at the top: limit 3.2 to 3.4, the warning on the page
- every file on the page with powered_psu, in copies of examples 02, 03 and 04: the output on the page
