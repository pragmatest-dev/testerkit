# fixtures/wire-a-fixture
Checked: f1fa48c8
Code:
- src/testerkit/cli/fixture.py
- src/testerkit/store.py
- src/testerkit/pytest_plugin/helpers.py
Decisions: Y126, Y45, Y123
Claims:
- reads only files for a passive fixture, connects an active one: src/testerkit/cli/fixture.py, fixture_check
- the serial is asked for only when the policy is on: src/testerkit/pytest_plugin/hooks.py, _resolve_fixture_serial
Runs:
- copy of examples/06-station-instruments: fixture check and the same with uut_pin TP_OUT; validate gives the same message
- fixture check of a fixture with a simulated load: only connect and disconnect were called
Open issues that change this page: none
