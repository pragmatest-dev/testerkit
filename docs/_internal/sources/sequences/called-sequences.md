# sequences/called-sequences
Checked: d23454b9
Code:
- src/testerkit/models/sequence.py
- src/testerkit/execution/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/cli/runs.py
Decisions: Y21, Y54, Y161, Y187, Y111
Claims:
- "a file in the same sequences/ folder", unknown name: src/testerkit/execution/sequence.py, load_called
- undeclared params, sweeps and roles, cycles: src/testerkit/execution/sequence.py, check_calls
- what a call can and can't state: src/testerkit/models/sequence.py, SequenceStepConfig, _CALL_REMOVED_KEYS
- "roles gives the called sequence another instrument": src/testerkit/execution/sequence.py, translate_roles
- "A stop there ends only the call", the call's own on_fail and on_error: src/testerkit/pytest_plugin/hooks.py, _stop_failed_calls
- "never to a sequence it calls": src/testerkit/execution/sequence.py, called_sequence
- paths with -v: src/testerkit/cli/runs.py, show
Runs (a project with the page's sequences, and a simulated supply and multimeter in conftest.py):
- usb_board, power_board: passed; power_board with max_current 0.04: the output on the page
- power_up alone: passed, the supply stays on
- a call in steps: failed and the run goes on; with on_fail stop the rest never_ran; errored and the run stops; with on_error continue it goes on
- on_fail stop inside: the call ends, its cleanup runs, the caller goes on
- an undeclared parameter, limits, timeout_seconds, a missing file, a file in a subfolder, a sequence that calls itself: refused
- a tighter i_in limit at the top of the caller: not applied inside the call
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the callers are usb_board and motor_board (12 V); every output on the page
Open issues that change this page: #220 (main: beside setup: and cleanup:)
