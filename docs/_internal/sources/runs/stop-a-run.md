# runs/stop-a-run
Checked: 9edc7f8b
Code:
- src/testerkit/pytest_plugin/stop_signals.py
- src/testerkit/pytest_plugin/sequence_cleanup.py
- src/testerkit/pytest_plugin/xdist_workers.py
- src/testerkit/execution/lifeline.py
- src/testerkit/signals.py
- src/testerkit/api/serve_stop.py
- src/testerkit/api/app.py
- src/testerkit/api/runner.py
- src/testerkit/execution/site_runner.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/instruments/lifecycle.py
- src/testerkit/cli/runs.py
Decisions: Y218 (197), Y238, Y252
Claims:
- Ctrl-C, a closed terminal and SIGTERM stop a run, cleanup steps still run: src/testerkit/pytest_plugin/stop_signals.py (module docstring, stop); src/testerkit/pytest_plugin/sequence_cleanup.py, SequenceCleanup
- "The first Ctrl-C interrupts the running test. Further ones don't cut cleanup short", with the reason: Y218 (197); src/testerkit/pytest_plugin/stop_signals.py, _decide, _gate_status
- "a driver call that can't be interrupted has to return first": src/testerkit/pytest_plugin/stop_signals.py, install (Python runs handlers on the main thread; not run)
- "an output could otherwise stay on with nobody there": Y238 (its recorded reason)
- on macOS and Windows a closed terminal is untested: Y238 (old log, "Built (Linux only; macOS and Windows untested)")
- nohup: Y252; src/testerkit/pytest_plugin/stop_signals.py, install
- a run from the browser belongs to the server: Y238; src/testerkit/execution/lifeline.py, Lifeline, _watch; no stop route in src/testerkit/api/app.py
- the server waits for cleanup: src/testerkit/api/serve_stop.py, wait_for_runs_on_stop, _waiting_for
- cleanup has no time limit, with the reason: Y238
- Ctrl-\ ends the run now, disconnects, records aborted; not on Windows: src/testerkit/pytest_plugin/stop_signals.py, _end_now, _disconnect_all, _skip_hint
- disconnect() or close() on the drivers TesterKit connected: src/testerkit/instruments/lifecycle.py, disconnect; src/testerkit/pytest_plugin/hooks.py, _disconnect_targets
- Windows has no forced end, and a stop ends its sites without cleanup: src/testerkit/pytest_plugin/stop_signals.py, _skip_hint; src/testerkit/execution/site_runner.py, _stop_site (not run)
- a run the server starts has --uut-serial in its command: src/testerkit/api/runner.py, _run_pytest
- pytest.exit() and --stepwise skip cleanup steps: src/testerkit/pytest_plugin/sequence_cleanup.py, _ended_early (pytest.exit() not run)
- 10 seconds with pytest -n: pytest-xdist 3.8.0, xdist/workermanage.py, EXIT_TIMEOUT
- Python 3.13 and finally: the warning TesterKit prints at the start of each run on that version
- a canceled prompt stops the run and cleanup steps run: src/testerkit/prompts/core.py, _take_offer
- "Over ssh": src/testerkit/pytest_plugin/stop_signals.py (SIGHUP, and the check for a terminal that is gone); ClientAliveInterval: sshd_config(5). No ssh connection was cut
Runs (a new project with its own data folder, the sequence on the page, a station with a simulated supply that writes down each call; switching off takes 3 seconds; in a pseudo-terminal on Linux):
- Ctrl-C during soak: output OFF, then disconnect, run terminated
- Ctrl-C during soak and again during power_off: the output on the page (lines left out), power_off finished, run terminated; testerkit show: the output on the page (lines left out)
- Ctrl-C, then Ctrl-\ during power_off: power_off cut off, disconnect called, power_off and run aborted
- terminal closed during soak: output OFF, disconnect, run terminated
- nohup pytest, terminal closed during soak: the run went on to its end with cleanup
- kill -9 on pytest: no OFF, no disconnect; RUNNING at first, aborted when looked at again within a minute
- testerkit serve, run started through POST /api/runs, kill <process id> on its pytest process: cleanup ran, run terminated, server went on
- the same, Ctrl-C in the server's terminal: the message on the page, cleanup ran, run terminated
- --stepwise with a failing final_check: no OFF, disconnect called, run aborted
- pytest -n 1, a fixture whose cleanup takes 20 seconds, Ctrl-C: cleanup began and never finished, pytest ended about 10 seconds after the stop, run terminated
- pgrep -af pytest during a nohup run and a run of the server: each command contains --uut-serial=<serial number>
- Ctrl-\ during soak: power_off never ran, no OFF, disconnect called, run aborted
- a prompt canceled with dialogs answer --cancel: OFF, disconnect, run terminated
- pytest in tmux, a second terminal attached and closed: the run passed
