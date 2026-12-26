# sequences/failures-and-errors
Checked: 9e604928
Code:
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/sequence_cleanup.py
- src/testerkit/execution/sequence.py
Decisions: Y187, Y193, Y209, Y214, Y218 (190), Y218 (199), Y218 (201)
Claims:
- defaults: src/testerkit/pytest_plugin/hooks.py, _policy_of
- order of the levels: src/testerkit/execution/sequence.py, cascade
- failed and also errored: src/testerkit/pytest_plugin/hooks.py, _SequenceStepGate.pytest_runtest_protocol
- a stop ends the innermost call: src/testerkit/pytest_plugin/hooks.py, _stop, _stop_failed_calls
- a loop over vectors: src/testerkit/pytest_plugin/hooks.py, loop_limit_failures
Runs (one simulated power board project):
- the four rows of the table
- on_fail at the top of the sequence and of the profile, a step that opts out, null
- a call that fails and errors, with and without the settings on the calling step, with a profile on_fail
- a sweep and a vectors loop with a failed vector, a sweep with an errored one, under both settings
- a missed limit followed by a broken fixture
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the sequence is warm_board; an errored rail: the output on the page
Open issues that change this page: none known
