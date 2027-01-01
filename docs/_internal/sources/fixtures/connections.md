# fixtures/connections
Checked: 9ca1bf40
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
- validate notes a characteristic wired at only some pins (#428): src/testerkit/cli/validate.py, _partly_connected_notes
- a named connection at another pin is an error: src/testerkit/execution/connections.py, _named_connections
- the loop operates nothing: src/testerkit/execution/connections.py, ConnectionIterator.__next__
- fields in results only from a loop or `connection=`: src/testerkit/execution/run_scope.py, _auto_traceability
Runs:
- two connections on one pin: the message; with functions: the loop finds the DC one, pins stops
- measurements in a loop, through pins and by plain argument: the fields in the JSON report
- named like the characteristic, outside a loop: tests/test_execution/test_connections_resolution.py, test_a_characteristic_name_gives_no_pin
- src/testerkit/models/test_config.py, FixtureConnection.instrument_terminal: free text; examples/06-station-instruments has no connection at TP_GND
Open issues that change this page: none
