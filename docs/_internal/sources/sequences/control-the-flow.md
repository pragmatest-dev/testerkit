# sequences/control-the-flow
Checked: 9e604928
Code:
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/cli/runs.py
Decisions: Y19, Y162, Y193, Y218 (190), Y218 (192)
Claims:
- see dependencies, failures-and-errors and timeouts
Runs (one simulated power board project):
- every state of the files on the page, and the final one with RAIL_V = 3.31
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the page's files, copied from it: as created, input_current moved, requires, on_fail: stop, a hanging meter with a limit of 5 s, the final state
- Windows, time.sleep: src/testerkit/execution/step_timeout.py, _Clock._on_timer (read, not run on Windows)
Open issues that change this page: none known
