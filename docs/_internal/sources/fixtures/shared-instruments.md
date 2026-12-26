# fixtures/shared-instruments
Checked: f1fa48c8
Code:
- src/testerkit/execution/sites.py
- src/testerkit/execution/site_runner.py
- src/testerkit/pytest_plugin/reservation.py
- src/testerkit/instruments/server.py
Decisions: Y218 (64), Y218 (184), Y241 (not built)
Claims:
- shared by role in the connections of two sites: src/testerkit/execution/sites.py, detect_shared_instruments
- connected by the pytest you started: src/testerkit/execution/site_runner.py, _run_subprocess_mode
- refusals: src/testerkit/pytest_plugin/reservation.py, unnamed_access, long_lived_access
- mocks take turns: src/testerkit/execution/site_runner.py, _run_subprocess_mode (turn_stand_ins)
Runs:
- two sites on one simulated multimeter: one connect, the times on the page, rounded from its log
- psu taken only as an argument: connected by each site
- instrument("dmm") and a module fixture: refused
- a driver reporting another model: both sites stop, no run
- psu only as an argument, two sites: with a resource_name connected twice, one after the other; without: both at once
Open issues that change this page: Y241
