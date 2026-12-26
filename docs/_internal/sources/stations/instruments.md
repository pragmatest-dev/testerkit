# stations/instruments
Checked: daebbc7a
Code:
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/lifecycle.py
- src/testerkit/execution/role_clashes.py
- src/testerkit/models/instrument.py
Decisions: Y58, Y198, Y218 (42), Y226
Claims:
- "before the first test, and only those the selected tests use": src/testerkit/pytest_plugin/run_instruments.py, connect_before_step_one, run_roles
- "instrument(\"dmm\")" connects at that moment, a failure ends the run: src/testerkit/pytest_plugin/run_instruments.py, connect_role
- name in both places: src/testerkit/pytest_plugin/hooks.py, _refuse_conftest_instruments; src/testerkit/execution/role_clashes.py, role_clash
- "before any test has run": Y218 (42)
- saved instrument data: src/testerkit/instruments/pool.py, InstrumentPool._emit_connected; src/testerkit/models/instrument.py, InstrumentRecord
- a measurement names its instrument in a loop over connections: src/testerkit/execution/connections.py, ConnectionIterator (sets the active connection); src/testerkit/execution/run_scope.py, _auto_traceability
- mocks connect nothing: src/testerkit/instruments/lifecycle.py, load_and_connect
Runs (PyVISA against simulated instruments on the same PC; the addresses on the page were redirected to them):
- the page's test: passed; the supply got its three commands and *IDN?
- one test that uses only dmm: the supply was never contacted
- nothing listening at the address: the error on the page
- dmm in conftest.py too: the error on the page
- --mock-instruments: no contact, 3.31 V
- instrument("dmm") at the wrong address: that test failed, the next one did not start
- testerkit show -f json: the instruments list
- the saved measurements of the page's test: no instrument role
- the test with a current limit and a wait: the supply got VOLT, CURR, OUTP ON, OUTP OFF, *IDN?
