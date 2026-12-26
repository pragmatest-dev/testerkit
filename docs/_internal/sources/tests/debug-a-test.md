# tests/debug-a-test
Checked: 9edc7f8b
Code:
- examples/04-sequence/tests/test_rail.py
- src/testerkit/execution/step_timeout.py
- src/testerkit/execution/paused_step.py
- editors/vscode/README.md
- editors/vscode/package.json
- editors/vscode/extension.js
Decisions: Y254, Y220, Y137
Claims:
- "timeout_seconds doesn't end it while a debugger is attached": src/testerkit/execution/step_timeout.py, _being_debugged; Y254; run below
- "Debug stands above each step and above the whole sequence", the box title, "press Escape": editors/vscode/extension.js, lens, start (no serial number: nothing starts)
- "Stop ends the step, and the cleanup steps run": editors/vscode/extension.js, debugSession; editors/vscode/README.md
- "the step's inputs, limits and observations": src/testerkit/execution/paused_step.py, PausedStep; editors/vscode/README.md
- "its steps keep their order": src/testerkit/pytest_plugin/hooks.py, _SequenceNarrowing._narrow
Runs (copy of examples/04-sequence, in a terminal):
- pytest -v sequences/board_check.yaml::rail: the output on the page; no_load is saved as skipped
- --pdb with a reading of 3.05 V: the output on the page; q: power_off never ran, the run is aborted; c: the next failure stops too, then power_off runs
- breakpoint(), 4 s at the prompt, limit 2 s: passed; the same limit without a debugger: errored
- breakpoint() and q: power_off never ran; Ctrl-C and c, also with --pdb: later steps never ran, power_off ran
- breakpoint() with no terminal: errored, power_off ran
- --pdb and a retry: the message on the page, power_off never ran; with -p no:rerunfailures: the debugger opens
- plain pytest, a fixture with cleanup and q: the cleanup ran
- not run: VS Code itself
- with the bench.py that waits: the outputs on the page
- --lf, --ff, --maxfail=2, --tb=line and --tb=no on a sequence with setup, cleanup and failed steps: as on the page
