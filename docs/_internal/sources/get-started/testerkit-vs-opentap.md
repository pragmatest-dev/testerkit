# get-started/testerkit-vs-opentap
Checked: d3a8a21b
Code:
- src/testerkit/models/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/client.py
- src/testerkit/data/models.py
Decisions: none
Claims:
- "goes to cleanup by default", "goes on with the next step": src/testerkit/pytest_plugin/hooks.py, StepPolicy, _policy_of; docs sequences/failures-and-errors
- what a step can run: src/testerkit/models/sequence.py, _step_kind
- outcomes, no inconclusive one, the worst decides: src/testerkit/data/models.py, Outcome, escalate_outcome
- OpenTAP (doc.opentap.io and github.com/opentap/opentap, opened 2026-12-26):
  - https://doc.opentap.io/User%20Guide/Introduction/Readme.html: test plan, steps, settings, verdicts, break conditions, parallel child steps, result listeners, CSV
  - https://doc.opentap.io/User%20Guide/CLI%20Usage/Readme.html: bench settings, external parameters, Test Plan Reference, package manager
  - https://doc.opentap.io/User%20Guide/Editors/Readme.html: Developer's System and TUI
  - https://doc.opentap.io/Developer%20Guide/Resources/Readme.html: DUT and Instrument classes, Open and Close
Runs (one simulated project):
- pytest --sequence power_board --uut-serial=SN001 -v: 3 passed (the page's test and step)
