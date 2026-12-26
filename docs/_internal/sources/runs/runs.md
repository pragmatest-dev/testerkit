# runs/runs
Checked: 7ae39de0
Code:
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/pytest_plugin/stop_signals.py
- src/testerkit/execution/lifeline.py
- src/testerkit/execution/run_scope.py
- src/testerkit/cli/runs.py
- src/testerkit/models/project.py
- src/testerkit/data/run_ids.py
- src/testerkit/data/events.py
- src/testerkit/data/schemas.py
- src/testerkit/data/_ipc_writer.py
- src/testerkit/data/_runs_duckdb_daemon.py
- examples/02-verify/tests/test_rail.py
- examples/02-verify/conftest.py
Decisions: Y229, Y234, Y198, Y225, Y238, Y252, Y218 (75), Y218 (80), Y218 (123)
Claims:
- "also leaves a run, so the readings aren't lost": Y229 (the worst fault is to capture no data)
- "the run starts with the first step or the first pytest fixture": src/testerkit/pytest_plugin/__init__.py, _run_scope (session fixture, used by every test), _open_run
- "checks your settings, asks, and connects those that a selected test or one of its fixtures takes, or that a sequence step names" (run_instruments.py, item_roles): src/testerkit/pytest_plugin/hooks.py, _start_after_collection; src/testerkit/pytest_plugin/run_instruments.py, connect_before_step_one
- "a misspelled key in testerkit.yaml": src/testerkit/models/project.py, ProjectConfig (extra keys forbidden)
- "the most recent runs": src/testerkit/cli/runs.py, runs (limit)
- "no test is selected, or every test is marked with pytest's skip: no run": src/testerkit/pytest_plugin/hooks.py, _all_skipped_by_config (only a skip: of the sequence or profile opens a run)
- "the terminal shows the reason", phase message: src/testerkit/pytest_plugin/phase_check.py, check_launch
- "the run contains every attempt" of a retry: src/testerkit/pytest_plugin/__init__.py, _run_scope (goes on in the run that is open)
- "get a run each", "one session": src/testerkit/pytest_plugin/hooks.py, _open_session_for_pytest; src/testerkit/data/events.py, RunStarted
- "the most severe of its steps (each step's last attempt), or of what ended the run early": src/testerkit/execution/run_scope.py, RunScope.finalize; src/testerkit/pytest_plugin/hooks.py, pytest_internalerror
- "when you press Ctrl-C or, on Linux, close its terminal", the exceptions (nohup): src/testerkit/pytest_plugin/stop_signals.py, module text; src/testerkit/execution/lifeline.py, signal_reason
- "saves the run as aborted": src/testerkit/data/_runs_duckdb_daemon.py, _sweep_once
- "from about the last second can be missing": src/testerkit/data/_ipc_writer.py, BufferedIPCWriter (flush_interval)
- "RUNNING", the start of the ID in lists: src/testerkit/cli/runs.py, _echo_runs_table; src/testerkit/data/run_ids.py, short_run_id
- "any unique start": src/testerkit/data/run_ids.py, resolve_run_id, AmbiguousRunIdError
- "names the unit, the phase, the station, the versions": src/testerkit/data/schemas.py, run row columns
Runs (copies of the examples, each with its own data folder):
- pytest tests/test_rail.py::test_rail_within_spec --uut-serial=SN001 (02-verify), testerkit runs, testerkit show: the output on the page, lines left out
- the same start again: a second run for SN001 with a new ID
- testerkit show 06: the same run; a start that two runs share: "is ambiguous"
- the same test with phases: {production: {}} added, files committed, --test-phase production: the message on the page, no run
- default_statoin: in testerkit.yaml: pytest stops with an error, no run
- test files not committed; unknown --sequence; test file with a failing import; -k that matches no test; station driver that raises (06-station-instruments): no run
- verify, then an error: run saved as errored with the reading; no serial number given: run saved with an empty serial
- a fixture that raises; a test fixture that doesn't exist: run saved as errored
- @pytest.mark.skip on every test: no run; skip: on every step of a sequence: run saved as skipped
- all tests of 02-verify, one of them retried: one run with both attempts
- examples/12-parallel-sites: two runs, one session ID; pytest -n 2: two runs for one serial number
- Ctrl-C, SIGTERM, terminal closed: terminated; nohup and terminal closed: passed
- kill -9 after 1 s, 3 s and 5 s: aborted within a minute, first reading kept; after 0 s and 0.3 s: no run saved
- testerkit runs during a run: RUNNING
