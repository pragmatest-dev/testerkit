# deployment/troubleshooting
Checked: f1fa48c8
Code:
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/execution/verify.py
- src/testerkit/cli/runs.py
- src/testerkit/cli/serve_cmd.py
- src/testerkit/ui/pages/explore.py
Claims:
- the 15 minutes and the minute: src/testerkit/data/_runs_duckdb_daemon.py, _classify_orphan; src/testerkit/models/data_options.py, RUN_ORPHAN_TIMEOUT_SECONDS
- "the 20 newest runs": src/testerkit/cli/runs.py, --limit
- "Check the data daemon": src/testerkit/ui/pages/explore.py
Runs:
- a run waiting at a prompt: testerkit run-status; killed with kill -9: aborted after 7 s
- a copy of examples/06-station-instruments, each mistake made on purpose: every message on the page
- a failed connection: no run in testerkit runs
- a prompt with nobody at the terminal: RUNNING, testerkit dialogs list shows the question
- two testerkit serve on one port: one line that names --port, exit code 1 (tests/test_cli/test_command_messages.py)
Not run: the power cut (see data/data-stores), the wait for an instrument (see stations/reservation)
