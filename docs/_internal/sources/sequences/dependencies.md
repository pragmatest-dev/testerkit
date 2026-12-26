# sequences/dependencies
Checked: 9e604928
Code:
- src/testerkit/execution/sequence.py
- src/testerkit/models/sequence.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y8, Y19, Y162, Y218 (76), Y218 (185)
Claims:
- passed or done, in this run: src/testerkit/execution/sequence.py, unmet_requirement; src/testerkit/pytest_plugin/hooks.py, _SequenceStepGate._outcome_of
- last attempt, all vectors: src/testerkit/pytest_plugin/hooks.py, _outcome_of (retry_aware_rollup)
- later, unknown, circular names: src/testerkit/execution/sequence.py, check_requires
- no requires in cleanup: src/testerkit/models/sequence.py, SequenceConfig._check_cleanup_steps
- required steps run too: src/testerkit/execution/sequence.py, required_steps
Runs (one simulated power board project):
- rail at 3.05 V; rail errored, with and without on_error: continue; power_on errored
- -k burn_in, -k input_current, a step id
- a retried rail that passes the second time; a swept step with one failed vector; a call that failed
- testerkit validate: later, unknown, own name, a circle, a step inside a call, a cleanup step
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the sequence is warm_board; a step that requires the setup step power_on: runs
- an unknown name: the message on the page
Open issues that change this page: none known
