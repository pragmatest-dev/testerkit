# stations/reservation
Checked: daebbc7a
Code:
- src/testerkit/pytest_plugin/reservation.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/locks.py
- src/testerkit/models/sequence.py
Decisions: Y218 (184), Y218 (189)
Claims:
- what a test takes, before setup until after teardown: src/testerkit/pytest_plugin/reservation.py, item_take; src/testerkit/pytest_plugin/hooks.py, _reserve_before_setup, _release_after_teardown
- all sweep values and retries: src/testerkit/pytest_plugin/hooks.py, _reserve_step
- all or none: src/testerkit/instruments/pool.py, InstrumentPool._take_together
- connecting and disconnecting aren't reserved: src/testerkit/instruments/pool.py, InstrumentPool.connect, disconnect
- one user account, the address as written: src/testerkit/instruments/locks.py, _testerkit_home, _lock_dir, _sanitize_resource
- no reservation against other runs without resource_name or for a mock: src/testerkit/instruments/pool.py, InstrumentPool._lock_role
- a skipped test: src/testerkit/pytest_plugin/hooks.py, _ReserveBeforeFixtures, _skipped_before_setup
Runs (PyVISA against simulated instruments on the same PC; the addresses on the page were redirected to them):
- the two sites on the page, 1.5 s per reading: the readings came one after the other
- two runs of the sequence: with reserve they took turns; without it the first switched the supply off just before the second measured
- the same two runs with separate TesterKit home folders, as two user accounts have: not kept apart
- a script holding dmm: the test printed nothing while waiting, Ctrl-C ended it; its connection was made before the wait
- the script killed with kill -9: the next test ran at once
- a sweep of three values and a retry: one reservation each; a class with usefixtures: kept for the class
- reserve: [psux]: the error on the page
- a run whose driver switches the output off in disconnect() ended while another run held the supply: the output went off during the other run's test
