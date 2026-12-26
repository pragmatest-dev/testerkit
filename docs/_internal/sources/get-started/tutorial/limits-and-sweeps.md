# get-started/tutorial/limits-and-sweeps
Checked: 644d438b
Code:
- src/testerkit/execution/verify.py
- src/testerkit/pytest_plugin/autouse.py
Decisions: Y3
Claims:
- "In a production run, a missing limit stops the test": src/testerkit/models/project.py, PhasePolicy.verify_limit_configured; src/testerkit/execution/verify.py
Runs:
- pytest -v: 4 passed, the limits as before
- v_rial in the marker: passed with the warning on the page, reading saved as done
- linear(start=4.5, stop=5.5, count=3): the same three tests
