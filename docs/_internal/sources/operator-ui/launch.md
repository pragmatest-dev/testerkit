# operator-ui/launch
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/launch.py
- src/testerkit/ui/shared/services.py
Decisions: Y203, Y204, Y216, Y218 (17), (18), (37), (38), (39), Y251
Claims:
- "An input with a picture shows it under the field": src/testerkit/ui/pages/launch.py, _show_picture
- fields and what each sends: src/testerkit/ui/pages/launch.py, launch_page, submit_launch
- one serial number field per site, and which fixture it follows: src/testerkit/ui/shared/services.py, launch_sites; src/testerkit/ui/pages/launch.py, serial_fields, submit_launch
- required inputs: required or optional by phase, the checks, Start Test off: src/testerkit/ui/pages/launch.py, _required_input, check_inputs; src/testerkit/ui/shared/services.py, launch_rules_phase, launch_input_required, launch_field_problem, launch_input_problem
- the reason on the run's page: src/testerkit/api/runner.py, TestRunner.refusal, _usage_error_in; src/testerkit/ui/pages/results/live_parts.py, render_launching
- the locked sequence, the mock box following the profile: src/testerkit/ui/pages/launch.py, apply_profile, on_mock_change
- the test path lists folders: src/testerkit/ui/shared/services.py, discover_tests
- what the address keeps: src/testerkit/ui/pages/launch.py, _mirror_to_url
- Test Path offers folders: src/testerkit/ui/shared/services.py, discover_tests
- no screen names simulated instruments: grep of src/testerkit/ui/pages for "mock" finds only the launch form; the policies refuse mocks outside development (docs/profiles/policies.md)
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- every list opened; the address after each choice
- a sequence that is not the default profile's, and production on simulated instruments: both ended before the run started, with the reason in Output
- the form in an empty project
