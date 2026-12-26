# get-started/testerkit-vs-openhtf
Checked: d3a8a21b
Code:
- src/testerkit/client.py
- src/testerkit/models/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/instruments/pool.py
- src/testerkit/verbs.py
Decisions: none
Claims:
- "goes to cleanup by default", "goes on with the next step": src/testerkit/pytest_plugin/hooks.py, StepPolicy, _policy_of; docs sequences/failures-and-errors
- what a step can run: src/testerkit/models/sequence.py, _step_kind
- "no ready-made adapter": no OpenHTF import in src/testerkit
- "stops the test function at that line": src/testerkit/execution/verify.py, LimitFailure
- "verify takes numbers": src/testerkit/verbs.py, verify
- OpenHTF (github.com/google/openhtf, master, opened 2026-12-26): README.md (nomenclature), docs/event_sequence.md, examples/repeat.py, openhtf/plugs/user_input.py, openhtf/plugs/README.md, openhtf/core/measurements.py, openhtf/core/base_plugs.py
Runs (OpenHTF 1.6.3, simulated):
- the page's script: PASS, run saved as passed, output on the page
- 3.05 V: failed; measurement never set: failed; a phase that returns FAIL_AND_CONTINUE: failed; OSError in the plug: aborted
- a measurement without limit: done; a text measurement: callback error, shown only with -v, no run saved
- two measurements in one phase, the first out of range: the phase goes on, and the next phase runs
- the DMM class on top of a plug, named in a station file: test passed, tearDown ran at the end; the plug itself as driver: "could not connect", takes 1 positional argument
