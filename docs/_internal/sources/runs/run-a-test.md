# runs/run-a-test
Checked: 9edc7f8b
Code:
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/execution/profiles.py
- examples/07-profiles/testerkit.yaml
- examples/07-profiles/sequences/rail.yaml
Decisions: Y97, Y119
Claims:
- the lines of the header and their reasons: src/testerkit/pytest_plugin/hooks.py, pytest_report_header, pytest_report_collectionfinish; src/testerkit/pytest_plugin/helpers.py, phase_line, no_sequence_tip, sequence_narrowing
- "--test-phase=development" runs a profile of another phase: src/testerkit/pytest_plugin/helpers.py, requested_test_phase
- "refused if the profile names one / another one": src/testerkit/pytest_plugin/helpers.py, _choose_sequence
- setup, cleanup and required steps come back when a sequence is narrowed: src/testerkit/pytest_plugin/hooks.py, _SequenceNarrowing
- "Phases other than development refuse a start with steps left out": src/testerkit/pytest_plugin/phase_check.py, _steps_left_out, requirement all_steps_selected
- "refuses a start with simulated instruments": src/testerkit/pytest_plugin/phase_check.py
- --lf: src/testerkit/pytest_plugin/hooks.py, _SequenceNarrowing
Runs (copy of examples/07-profiles with its own data folder):
- each command on the page: the output on the page, lines left out
- --no-test-profile --no-sequence: vin not found, run errored
- --no-sequence alone, --sequence nope with a profile, --station bench_9: refused
- production with one test path: refused, steps left out named
- pytest started in tests/, mock instruments only in testerkit.yaml: no profile, no sequence, station found, the real driver is loaded
- one step of a sequence with setup and cleanup, by step and by -k: setup and cleanup ran
- --lf on a sequence with setup, cleanup, failed steps and a failed step with a sweep: setup, the failed steps and cleanup ran, the step with the sweep did not (cause not looked for)
