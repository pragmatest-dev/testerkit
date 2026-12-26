# get-started/tutorial/sequence
Checked: 644d438b
Code:
- src/testerkit/models/sequence.py
- src/testerkit/execution/sequence.py
- src/testerkit/store.py
Decisions: S1, S2
Claims:
- "they run in this order": src/testerkit/pytest_plugin/hooks.py, collect of the sequence file
Runs:
- pytest -v: 4 passed
- low: 3.32: 3 failed with the message on the page
- limit: for limits: stopped at collection with the message on the page
- pytest --no-sequence: fixture vin not found
- testerkit validate: OK
