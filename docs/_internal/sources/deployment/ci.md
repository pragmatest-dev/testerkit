# deployment/ci
Checked: f1fa48c8
Code:
- src/testerkit/prompts/core.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/cli/validate.py
Decisions: Y112, Y218 (120), Y223
Claims:
- which station the run uses: src/testerkit/copies.py, choose_station
- "stops the run at once": src/testerkit/prompts/core.py, _in_ci, _ask_interactively
- "allowed only in development": src/testerkit/pytest_plugin/phase_check.py, _mock_problems
Runs:
- two station files without default_station: refused; with --station bench_01: 9 passed; one station file: "(the only station definition)"
- a copy of examples/06-station-instruments with CI=true: the last two commands of the workflow (0); without --auto-confirm (2, the message); a mocked reading of 2.0 V and one of None (1); --test-phase production with mocks (4); -k without a match (5); a role the station lacks (2)
- a default profile with test_phase production: refused; with --test-phase development: 9 passed
- drivers.DMMM in the station file: the mocked run passes, validate fails
- --junitxml on a copy of examples/04-sequence: one testcase for each step and sweep value
Not run: the workflow file on GitHub
