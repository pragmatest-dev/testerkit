# sequences/actions
Checked: 9edc7f8b
Code:
- src/testerkit/models/sequence.py
- src/testerkit/execution/sequence.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y75, Y218 (185)
Claims:
- "takes the settings of a test step", the exception limits: src/testerkit/models/sequence.py, ActionStep
- "If the function judges anyway, the verdict counts", the warning: src/testerkit/execution/sequence.py, action_judges_text, takes_verify; src/testerkit/pytest_plugin/hooks.py, _warn_if_action_judged
- done, errored, passed: src/testerkit/pytest_plugin/hooks.py, _stamp_step_from_call_outcome
Runs (the project of sequences/sequences):
- power_on, input_current, power_off: done, passed, done
- power_on that raises OSError: the output on the page; the run is errored
- an action with limits: refused; with verify outside a limit: step and run failed, with the warning
- measure in an action: done; with a sequence limit of that name, the value outside it: passed, and a warning that it judged
- a sequence with only measure steps: the run is done
Runs after the reading review (daebbc7a, one simulated project for all pages):
- power_on raises OSError in power_board: the output on the page; limits on it: setup.1.limits, refused
- a sequence limit and a measure outside it in an action: the step passed, with a warning
Open issues that change this page: none known; the measure outcome is reported, without a number
