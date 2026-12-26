# reference/python-connect
Checked: 644d438b
Code:
- src/testerkit/connect.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/locks.py
- src/testerkit/data/event_store.py
Claims:
- "outcome has no effect today": src/testerkit/connect.py, StationConnection.stop
- "A simulated instrument is never in use", "does nothing and raises no error": src/testerkit/instruments/pool.py, InstrumentPool._lock_role
- "Events saved in the moment before the call can be missing": src/testerkit/data/event_store.py, EventStore.on_event (seen in a run)
