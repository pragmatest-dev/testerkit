# integrations/results-client
Checked: d3a8a21b
Code:
- src/testerkit/client.py
- src/testerkit/data/run_store.py
- src/testerkit/execution/phase_policy.py
Decisions: Y205, Y242; CLAUDE.md, catch-all results API
Claims:
- "`testerkit forward` sends these runs too": src/testerkit/cli/forward_cmd.py, _forward_runs_once; src/testerkit/replication.py, iter_new_run_artifacts
- judged at once, done without a limit, errored without a value: client.py, _build_measurement
- nothing saved before finish: client.py, RunBuilder.finish
- abort: client.py, RunBuilder.abort
- phase is a label, warning for an unknown one: client.py, _warn_on_unknown_phase
- numbers only: client.py, _to_float
- no start time: client.py, TesterKitClient.start_run (arguments)
Runs (one project, simulated instruments):
- the example, and show: the output on the page (first run also had the sweep of record_run.py)
- an error before finish: no run; finish in finally: passed; abort: aborted
- measure with None and a limit: errored; nominal only, 5.0 against 3.3: passed; "PASS": ValueError
- a run finished with no step: RUNNING in testerkit runs
- export of a client run: No events found; show -f csv: a file
- runs --json: project and commit are null; station_hostname is this computer's name
