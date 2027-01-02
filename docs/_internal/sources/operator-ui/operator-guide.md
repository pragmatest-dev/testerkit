# operator-ui/operator-guide
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/launch.py
- src/testerkit/ui/pages/results/live_parts.py
- src/testerkit/ui/shared/dialogs.py
- src/testerkit/ui/shared/layout.py
Decisions: Y251
Claims:
- fields, "Pick a part", the only part pre-selected: src/testerkit/ui/pages/launch.py, launch_page, submit_launch
- Confirm, OK, Cancel, Answer: src/testerkit/ui/shared/dialogs.py, create_prompt_container; src/testerkit/ui/pages/results/live_parts.py, render_waiting
- the address keeps part and profile, not the serial: src/testerkit/ui/pages/launch.py, _mirror_to_url
- closing the browser does not stop the run: docs/runs/stop-a-run.md
- no stop button: grep of src/testerkit/ui for stop, cancel and abort finds only the Cancel of a question
- ABORTED: docs/runs/stop-a-run.md
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- one unit taken through the form, a confirm and a choice, to PASSED and View Full Results
- the question closed with Esc, then Answer; the bell and its Go
- Cancel: TERMINATED
- a launch refused before it started: ENDED, the ERROR line in Output
- "beside ENDED": src/testerkit/api/runner.py, TestRunner.refusal; src/testerkit/ui/pages/results/live_parts.py, render_launching
- the browser closed on a waiting question: the run went on waiting
- Ctrl+C on the server with two runs waiting: both ended as terminated
