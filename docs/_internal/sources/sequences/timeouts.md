# sequences/timeouts
Checked: 9e604928
Code:
- src/testerkit/execution/step_timeout.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/prompts/core.py
Decisions: Y218 (192), Y218 (197), Y254, Y320
Claims:
- a sequence's clock, what interrupts it, what errors: src/testerkit/pytest_plugin/hooks.py, _SequenceStepGate.before_item, after_item and _time_up, _SequenceClocks
- the value on a call, under cleanup: src/testerkit/pytest_plugin/hooks.py, SequenceFile._plan_call
- the rules on the page: tests/test_execution/test_sequence_time_limit.py
- one attempt, the body only: src/testerkit/pytest_plugin/hooks.py, SequenceStepItem.runtest
- a wait for an instrument before the step: src/testerkit/pytest_plugin/hooks.py, _step_take (outside runtest)
- paused by a prompt: src/testerkit/prompts/core.py, paused_step_timeout
- debugger: src/testerkit/execution/step_timeout.py, _being_debugged
- vendor library, Windows: src/testerkit/execution/step_timeout.py, _Clock (read in the code, not run on Windows)
- Python 3.13 warning: src/testerkit/pytest_plugin/helpers.py, skipped_finally_warning
Runs (one simulated power board project):
- a meter that never replies, limit 10 s
- a finally of 3 s after a limit of 1 s; except Exception; a fixture slower than the limit
- a sweep, a vectors loop and a retry; a prompt open longer than the limit
- at the top of a profile and on a step: tests/test_execution/test_sequence_time_limit.py
- testerkit validate: 0, -1, "10s", on a prompt and on a call
Runs after the reading review (daebbc7a, one simulated project for all pages):
- a bare except and except Exception: errored in both
Open issues that change this page: none known
