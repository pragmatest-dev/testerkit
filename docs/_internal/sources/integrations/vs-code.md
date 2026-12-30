# integrations/vs-code
Checked: d3a8a21b
Code:
- src/testerkit/pytest_plugin/vscode.py
- src/testerkit/init.py
- src/testerkit/execution/step_timeout.py
Decisions: Y221, Y219, Y220, Y254
Claims:
- final attempt: pytest_plugin/vscode.py, report_final_attempts
- settings from init: init.py
- settings from the extension: editors/vscode/setup.js, showTests
- part and serial number of the next runs: editors/vscode/extension.js, develops and start
- a serial number for each site: editors/vscode/extension.js, sites and start
- time limit with a debugger: execution/step_timeout.py, _being_debugged
- needs 0.8.0, commands: editors/vscode/setup.js, editors/vscode/package.json
Runs (one project, simulated instruments):
- pytest with the copy of the Python extension's plugin in tests/fixtures/vscode_python: the lists with and without default_sequence, with tests, sequences and sequences/rail.yaml
- a step id and a test path: setup and cleanup ran too; a retried test: one result, success
- a test in no step: error that names --no-sequence
- mock_instruments false: the real drivers were called
- a step with timeout_seconds: 1 and a sleep of 2 s: errored alone, passed under debugpy
- vsce package: a .vsix file
- not run: the VS Code window, Debug Test, installing the .vsix
