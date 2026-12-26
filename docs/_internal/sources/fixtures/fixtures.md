# fixtures/fixtures
Checked: f1fa48c8
Code:
- src/testerkit/models/test_config.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/store.py
- src/testerkit/copies.py
- examples/06-station-instruments/fixtures/buck_3v3_bench.yaml
Decisions: Y67, Y139, Y69, Y70, Y45. No recorded reason for fixture files as such.
Claims:
- needs a fixture only for pins or connections: src/testerkit/pytest_plugin/helpers.py, item_needs_fixture
- the order of choice, only one that fits, several: src/testerkit/pytest_plugin/helpers.py, _explicit_fixture, decide_implicit_fixture, _pick_among
- every pin on the part, every role on the station: src/testerkit/store.py, check_fixture_fit
- a role on both station and fixture is an error: src/testerkit/store.py, station_with_fixture
- its own hardware excludes sites: src/testerkit/models/test_config.py, FixtureDefinition._active_fixture_has_no_sites
- serial number of a copy: src/testerkit/copies.py, choose_fixture_copy
Runs:
- copy of examples/06-station-instruments: fixture check, validate
- buck_3v3_bench and load_board, none chosen: the message; a phase other than development asks at the terminal; one: "the only fixture that fits"; none: refused
- a step with characteristics only, one fitting fixture: not chosen
- buck_3v3_bench with the role dvm: the message
- a fixture with a driver and a load: both connected, load taken as an argument; with sites: refused
- --fixture-serial FX-9: fixture_serial_number in run.started
Open issues that change this page: none
