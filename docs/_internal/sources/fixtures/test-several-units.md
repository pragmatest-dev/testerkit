# fixtures/test-several-units
Checked: f1fa48c8
Code:
- src/testerkit/execution/site_runner.py
- src/testerkit/execution/site_console.py
- src/testerkit/execution/uut_provider.py
Decisions: Y122, Y179, Y218 (148)
Claims:
- one row per site, questions one at a time: src/testerkit/execution/site_console.py, ProgressBoard, PromptDesk
- serials in addopts are lost: src/testerkit/execution/site_runner.py, _build_child_cmd; src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial
Runs:
- copy of examples/12-parallel-sites with the fixture, test and a driver with a channel argument, serials taken out of addopts: check, run, runs, show, --site right, one serial missing
- the same with the serials in addopts: empty serial numbers, also with --uut-serials typed
- a question at two sites in a terminal
- mock values per channel: SN001 3.31, SN002 3.29; the test without the channel: EmptyReading at both sites
- an instruction at two sites in a terminal; the lines at the end
Open issues that change this page: 117
