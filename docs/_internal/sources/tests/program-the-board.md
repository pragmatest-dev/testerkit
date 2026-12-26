# tests/program-the-board
Checked: 9edc7f8b
Code:
- examples/04-sequence/conftest.py
- examples/04-sequence/tests/test_rail.py
- src/testerkit/models/sequence.py
- src/testerkit/models/test_config.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y75, Y218 (185)
Claims:
- "An action that judges gives a warning": src/testerkit/models/sequence.py, ActionStep; Y75; run below
- "An error does so by default": Y218 (185); run below
- "0 keeps a retry that is set for the whole sequence away from this step": src/testerkit/models/test_config.py, RetryConfig; run below
Runs (copy of examples/04-sequence):
- the files of the page, extracted from it, pytest --sequence final: 4 passed; testerkit show: the output on the page; the instruments are simulated and the tool still ran
- without the firmware file: errored; the output on the page; the log is saved
- version "1.4.3": failed, output never ran, power_off ran
- version 1.4 without quotes: failed, "1.4.2" compared with the number
- program as action: passed with the warning
- retry of 2 for the sequence: with max_retries 0 one attempt, without it three attempts
- a tool that hangs, timeout=1: errored, the log is saved
- power_on with the current limit and the wait: 4 passed
- an OSError in power_on after enable_output: program and output skipped, power_off ran
