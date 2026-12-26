# sequences/write-a-sequence
Checked: 9edc7f8b
Code:
- examples/04-sequence (sequences/rail.yaml, tests/test_rail.py, conftest.py, testerkit.yaml, README.md)
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/cli/validate.py
- src/testerkit/cli/sequence.py
- src/testerkit/execution/sequence.py
- src/testerkit/store.py
Decisions: Y119
Claims:
- "Its tests switch the supply on and never off": examples/04-sequence/tests/test_rail.py; conftest.py, psu
- "Its name, without .yaml, is the name of the sequence": src/testerkit/store.py, load_sequence
- order of selection, the errors: src/testerkit/pytest_plugin/helpers.py, _choose_sequence
- the preview of vectors: src/testerkit/execution/sequence.py, check_sequence
- "without your comments": src/testerkit/cli/sequence.py, sequence_show
Runs (a copy of examples/04-sequence):
- testerkit validate on a copy of examples/04-sequence: the pass-by-pass preview and the warning for an argument with no value
- pytest -v with default_sequence, pytest --sequence rail: 7 passed, 1 rerun
- testerkit validate, sequence list, sequence show rail: the output on the page
- without the sweeps of rail_holds_across_input: validate OK, the run stops with the message on the page
- --sequence with --no-sequence, and an unknown name: errors
Runs after the reading review (daebbc7a, one simulated project for all pages):
- read: examples/04-sequence/tests/test_rail.py sets no current limit, has no wait and no switch-off
Open issues that change this page: none
