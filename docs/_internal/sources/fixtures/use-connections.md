# fixtures/use-connections
Checked: f1fa48c8
Code:
- src/testerkit/execution/connections.py
- src/testerkit/execution/run_scope.py
- src/testerkit/pytest_plugin/autouse.py
- src/testerkit/fixtures/manager.py
Decisions: Y233
Claims:
- declared and not looped: src/testerkit/pytest_plugin/autouse.py, _testerkit_resolve_connections
- another pin: src/testerkit/execution/run_scope.py, _refuse_another_pin
- empty loop, no fixture: src/testerkit/execution/connections.py, ConnectionIterator.__iter__
- None without connections: src/testerkit/pytest_plugin/autouse.py, _testerkit_resolve_connections
Runs:
- simulated drivers with a value per channel, and the example's mocks: copy of examples/06-station-instruments with the tests and sequence of the page: before, after, before in the new step (errored), for_characteristic, one common loop, pins, an unknown pin, no fixture
- the same copy with gnd_v added to the part: a characteristic whose pin is not wired
Open issues that change this page: none
