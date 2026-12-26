# fixtures/connections
Checked: f1fa48c8
Code:
- src/testerkit/models/test_config.py
- src/testerkit/execution/connections.py
- src/testerkit/execution/run_scope.py
- src/testerkit/fixtures/manager.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/autouse.py
Decisions: Y121, Y233, Y123
Claims:
- one per pin and function: src/testerkit/models/test_config.py, FixtureDefinition._check_one_connection_per_pin_and_function, connection_for_pin
- derived from characteristics: src/testerkit/execution/connections.py, _resolve_chars_to_connections
- a named connection at another pin is an error: src/testerkit/execution/connections.py, _named_connections
- the loop operates nothing: src/testerkit/execution/connections.py, ConnectionIterator.__next__
- fields in results, name equal to a characteristic: src/testerkit/execution/run_scope.py, _auto_traceability
Runs:
- two connections on one pin: the message; with functions: the loop finds the DC one, pins stops
- measurements in a loop, through pins, by plain argument, and named like the characteristic: the fields in the JSON report
- src/testerkit/models/test_config.py, FixtureConnection.instrument_terminal: free text; examples/06-station-instruments has no connection at TP_GND
Open issues that change this page: none
