# get-started/tutorial/part
Checked: 644d438b
Code:
- src/testerkit/models/part.py
- src/testerkit/execution/verify.py
Decisions: none
Claims:
- "The project has one part, so the run uses it": run header "part: power_board (the only part definition)"
Runs:
- pytest -v: 4 passed, limit 3.201 to 3.399
- value: 3.5: 3 failed, limit 3.395 to 3.605, spec: rail_3v3
