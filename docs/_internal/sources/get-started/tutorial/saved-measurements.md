# get-started/tutorial/saved-measurements
Checked: 644d438b
Code:
- src/testerkit/execution/verify.py
- src/testerkit/models/test_config.py
Decisions: Y193, Y238
Claims:
- "both ends included": src/testerkit/models/test_config.py, Limit.comparator (GELE)
- "saves the reading first, then stops the test": src/testerkit/execution/verify.py, LimitFailure
Runs:
- pytest -v: 4 passed; the readings as on the page
- meter at 3.12 V: 3 failed, readings saved
- TimeoutError from the meter: pytest FAILED, testerkit show errored
