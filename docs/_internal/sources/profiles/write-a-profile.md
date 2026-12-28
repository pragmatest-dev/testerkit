# profiles/write-a-profile
Checked: 9ca1bf40
Code:
- src/testerkit/models/project.py
- src/testerkit/execution/profile_steps.py
- src/testerkit/execution/profiles.py
- src/testerkit/execution/verify.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/cli/profile.py
- src/testerkit/cli/validate.py
Decisions: Y79, Y90, Y95, Y97, Y118, Y119, Y120, Y127, Y201, Y218 (60), Y218 (76), Y218 (193)
Claims:
- "The file name without .yaml is its name": src/testerkit/execution/profiles.py, resolve_active_profile; ProjectConfig.profiles is filled from profiles/<name>.yaml
- the table of overrides: src/testerkit/execution/profile_steps.py, override_step (the merged fields are in _BY_NAME), step_skip
- "name: null takes that entry of the step away": src/testerkit/execution/profile_steps.py, override_step; src/testerkit/execution/sequence.py, effective_step
- "the message names the profile's file and key", "A mistake in the sequence itself names the sequence's file": src/testerkit/execution/profile_steps.py, Layer.blame
- "written call/step": src/testerkit/execution/profile_steps.py, check_profile_steps
- "A value under params replaces a sweep of the same name": src/testerkit/execution/profile_steps.py, override_step
- "it only checks the one the run uses", "A station file that takes its settings from a listed station, with base:, is allowed too": src/testerkit/execution/profiles.py, validate_phase_wiring
- "validate lays the profile over its sequence": src/testerkit/cli/validate_profiles.py, check_profile_file
- "whether they come from the sequence or the profile": src/testerkit/cli/profile.py, profile_show (--json)
- "use the full pytest name": src/testerkit/execution/profile_steps.py, discovered_keys, ambiguous_keys
- "Settings that only a sequence has are refused under steps:": src/testerkit/execution/profile_steps.py, check_discovered_steps
- "A misspelled reading name gives a warning after the step": src/testerkit/pytest_plugin/unused_limits.py, end_item; override_step merges limits by name
- "A limit in the test code wins": src/testerkit/execution/verify.py, the limit argument of verify
- "also skips the steps that require it": src/testerkit/execution/profile_steps.py, skip_effects
Runs (a project with the sequence power_board and simulated drivers of its own):
- pytest -v --test-profile lab, with the file of the page: the output on the page, 5 passed, 1 skipped
- the same with the step written rial: collection error with the message on the page (its last lines), no test run; testerkit validate reports the same
- --station bench_2: refused, message on the page; a station with base: bench: 4 passed
- --test-profile lap: the error on the page
- --sequence other with a profile of power_board: refused
- an unknown key (sequense): refused by pytest and by testerkit validate
- limits with v_rial, rail of 3.22 V: 4 passed, testerkit validate says OK; the warning checked on a copy of example 04
- testerkit validate profiles/lab.yaml of the page's project prints the vectors of rail (run again for profile checks)
- params: {vin: 5.0} on rail: rail runs once
- verify with limit= in the code and a tighter limit in the profile, rail of 3.22 V: passed
- testerkit validate profiles/lab.yaml, testerkit profile list, profile show lab, profile show lab --json: as on the page (the list on the page was printed before rail_only.yaml is added there)
- --test-profile rail_only: 2 passed; with a rail of 3.22 V: test_rail failed; with default_sequence set: still a plain run; with --sequence: refused
- rail_only with a second test_rail in another file: refused, the message gives the full names
- params under steps: in a profile without a sequence: refused
