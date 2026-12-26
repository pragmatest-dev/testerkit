# get-started/tutorial/station-and-fixture
Checked: 644d438b
Code:
- src/testerkit/models/station.py
- src/testerkit/execution/connections.py
- src/testerkit/pytest_plugin/autouse.py
- src/testerkit/instruments/mocks.py
Decisions: Y41, Y60, Y198, Y218 (184), Y257
Claims:
- "A test whose step has connections must use the loop": src/testerkit/pytest_plugin/autouse.py, _testerkit_resolve_connections
Runs:
- pytest -v with the station: 4 passed, Station: bench_01
- psu and dmm in conftest.py and in the station: the run is refused, names both
- with the fixture and the loop: 4 passed; testerkit show -f json has the fields on the page
- without the loop: rail errored
