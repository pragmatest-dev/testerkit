# runs/bench-sessions
Checked: 9edc7f8b
Code:
- src/testerkit/connect.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/locks.py
- src/testerkit/instruments/lifecycle.py
- src/testerkit/instruments/observer.py
- src/testerkit/instruments/observers/generic.py
- src/testerkit/channels.py
- src/testerkit/files.py
- src/testerkit/verbs.py
- src/testerkit/signals.py
- examples/09-instrument-streaming/stations/bench_01.yaml
- examples/09-instrument-streaming/drivers/dmm.py
Decisions: none recorded (the reason is asked of the owner)
Claims:
- default station, KeyError for a role, same driver again: src/testerkit/connect.py, connect, StationConnection.instrument
- session without a run: src/testerkit/connect.py, StationConnection.start (session_type interactive)
- disconnect() or close() at the end, also after an error or Ctrl-C: src/testerkit/connect.py, __exit__, stop; src/testerkit/instruments/lifecycle.py, disconnect
- mock_instruments in testerkit.yaml is not read; mock: true of a role is: src/testerkit/connect.py, connect, StationConnection.instrument
- each reading is a sample of role.name: src/testerkit/instruments/observers/generic.py, on_call; src/testerkit/instruments/observer.py, read
- station.observe: src/testerkit/connect.py, observe; files need session_id: src/testerkit/files.py, _resolve_session_id
- the verbs need a test: src/testerkit/verbs.py
- reservation at once or with timeout, reserve=False, reservation(): src/testerkit/connect.py; mocks take no lock: src/testerkit/instruments/pool.py, _lock_role
- after ResourceInUse the next instrument() returns the driver unreserved: src/testerkit/connect.py, StationConnection.instrument (role already active)
Runs (a copy of the example with its own data folder, Linux):
- monitor.py: readings, channel dmm.voltage, not in testerkit runs
- channels.stream of a recorded reading: 50 readings gave 100 samples
- verify, measure, observe, stream in a session: the RuntimeError on the page; files.write without session_id refused, with it saved
- two processes: ResourceInUse, reserve=False reads, timeout=30 waits; second instrument() after the error reads without a reservation; disconnect first, then it waits again
- pytest while a session holds the multimeter: the test waited until the session ended, then passed
- mock_instruments: true in testerkit.yaml: connect() gave the real driver class, mock=True a mock; a mock is not blocked
- Ctrl-C, SIGTERM, end of the process without stop(): disconnect() called or session closed; kill -9: next session gets the instrument
- the script on the page, and files.write after "from testerkit import files": worked; "import testerkit" alone gives AttributeError for testerkit.files
