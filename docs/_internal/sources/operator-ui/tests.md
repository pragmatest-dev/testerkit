# operator-ui/tests
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/tests/list.py
- src/testerkit/ui/pages/tests/detail.py
- src/testerkit/ui/pages/launch.py
- src/testerkit/ui/shared/services.py
Decisions: none
Claims:
- which files are listed: services.py, walk_test_files
- runs are matched by the test a step ran: tests/list.py, _render_module_row; services.py, step_path_stats, module_test_key, observed_only_step_paths
- Launch has no parameter for a test: launch.py, launch_page
- Test Path offers folders: src/testerkit/ui/shared/services.py, discover_tests
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- examples/10 without a sequence: test_burn_in.py, 1 runs
- /launch?test=tests/test_rail.py: Test Path is empty
