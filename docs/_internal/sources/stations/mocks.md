# stations/mocks
Checked: daebbc7a
Code:
- examples/01-vanilla
- examples/06-station-instruments
- src/testerkit/instruments/mocks.py
- src/testerkit/instruments/lifecycle.py
- src/testerkit/execution/mocks.py
- src/testerkit/execution/profiles.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/connect.py
Decisions: Y73, Y223
Claims:
- the order of the settings: src/testerkit/pytest_plugin/helpers.py, mocks_active; src/testerkit/execution/profiles.py, mock_instruments_default
- what a mock returns: src/testerkit/instruments/mocks.py, Mock, _make_mock_method
- "accepts any method name": src/testerkit/instruments/lifecycle.py, load_and_connect
- --no-mock-instruments keeps mock: true: src/testerkit/pytest_plugin/run_instruments.py, build_instrument_records
- mocks on a step: src/testerkit/execution/mocks.py, install_mocks
- refused outside development: src/testerkit/pytest_plugin/phase_check.py, _mock_problems; src/testerkit/pytest_plugin/run_instruments.py, _refuse_mocked_role
Runs:
- a station with one real (simulated driver) and one mocked role: only the first connected, also with --no-mock-instruments
- the variable, a profile with mock_instruments: false, pytest in tests/, connect(): the driver was connected; connect(mock=True): not
- a constant, nominal/sigma, a dict and side_effect; a property in mock_config: the TypeError
- mocks on a real instrument: the other calls reached the driver; a misspelled role: warning
- mock_instruments in a sequence: refused; the messages for phase production
- the JSON report: mocked per instrument
- TESTERKIT_MOCK_INSTRUMENTS=true with mock_instruments: true in testerkit.yaml: the instrument was contacted
- side_effect and return_value TimeoutError in a sequence, and TimeoutError in mock_config: text is returned, nothing raised; the marker with TimeoutError("no reply"): raised
