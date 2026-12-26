# get-started/tutorial/plain-test
Checked: 644d438b
Code:
- examples/01-vanilla
- src/testerkit/init.py
Decisions: none
Claims:
- the pytest ideas: the linked sections of the pytest documentation (anchors opened 2026-12-26)
Runs:
- pytest -v: 4 passed
- pytest -v -k input_current: 1 passed, 3 deselected
- testerkit show: Measurements: 0
