# tests/sweep-a-condition
Checked: 9edc7f8b
Code:
- examples/02-verify/tests/test_rail.py
- examples/03-inline-limits/tests/test_rail.py
- examples/04-sequence/sequences/rail.yaml
- src/testerkit/expand.py
- src/testerkit/utils/generators.py
- src/testerkit/execution/profile_steps.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y192, Y214, Y218 (193, 201)
Claims:
- "It replaces the marker's sweep": run below; tests/sweeps, sources
- "with sweeps or with one fixed value", "the sweep applies": src/testerkit/execution/profile_steps.py, override_step; Y218 (193); runs below
- "start and stop are both included", "A step that misses stop is refused": src/testerkit/utils/generators.py, linear, logarithmic; runs below
- "never loops over it is errored": src/testerkit/pytest_plugin/__init__.py, vectors; run below
- "a failed verify in this loop doesn't stop the test": src/testerkit/pytest_plugin/hooks.py, loop_limit_failures; run below
- "on_fail: stop also ends a loop over vectors", "pytest -x stops both forms": src/testerkit/pytest_plugin/hooks.py, loop_limit_failures; Y214, Y218 (201); runs below
- "the stop ends the called sequence, and the caller goes on": src/testerkit/pytest_plugin/hooks.py, _stop; run below
Runs:
- copy of examples/02-verify with powered_psu and a supply that logs its calls: pytest -v tests/test_input_range.py: the output; off and on for each vector
- tests/test_input_loop.py: one test, three readings, on and off once
- pytest -v --sequence rail_sweep: five vectors, then the next step
- pytest --test-profile nominal: the step once, at 5.0 V; a profile with sweeps: its values
- with on_fail: stop and the multimeter at 3.12 V: the output on the page, with and without vectors
- pytest -x, 3.12 V: one reading, with and without vectors; without -x: three
- the sequence called from another one with a later step: the later step runs
- the linear, logarithmic and repeat forms in YAML; linear 3.3 to 5.5 by 0.5 in a marker, in a sequence and with testerkit validate: the message
- a test that takes vectors without a loop: errored
- a vectors loop with a failing verify and a measure after it: both saved for every vector, test failed
- the files of the page with the settling waits, output_voltage as the second step: the outputs on the page; testerkit validate prints the vectors
