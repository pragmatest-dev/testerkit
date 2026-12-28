# tests/sweeps
Checked: 9ca1bf40
Code:
- examples/02-verify/conftest.py
- src/testerkit/expand.py
- src/testerkit/utils/generators.py
- src/testerkit/models/test_config.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/step_code.py
- src/testerkit/pytest_plugin/sweeps.py
- src/testerkit/analysis/steps_query.py
- src/testerkit/cli/runs.py
- src/testerkit/data/measurement_text.py
- src/testerkit/ui/pages/results/detail.py
Decisions: Y3, Y6, Y11, Y12, Y47, Y149, Y165, Y193, Y214, Y218 (193, 201)
Claims:
- "one set of conditions that a sweep produces": Y3; src/testerkit/models/test_config.py, sweep_rows
- "Layers are nested, so they multiply", "Names in one layer are paired": src/testerkit/models/test_config.py, SweepEntry, sweep_rows; Y6
- "The lists must have the same length": src/testerkit/models/test_config.py, _check_zipped_lengths; src/testerkit/pytest_plugin/hooks.py, pytest_generate_tests
- "A generator is a function that returns a list": src/testerkit/utils/generators.py, linear, logarithmic
- "The test's arguments decide who loops": src/testerkit/pytest_plugin/hooks.py, pytest_generate_tests; Y47
- "After a missed limit, the remaining vectors run by default": src/testerkit/pytest_plugin/__init__.py, vectors; Y218 (201)
- "an error, unlike a false assert, stops the run by default": Y193, Y218 (190); run below
- "A test class", "all its tests run for one vector", "In a sequence, each step runs all vectors first": src/testerkit/pytest_plugin/hooks.py, _reorder_class_sweep_items; runs below
- "A whole sequence, or a called sequence", "through parameters": Y12, Y21, Y54; runs below
- "the lower one is the outer loop": https://docs.pytest.org/en/stable/how-to/parametrize.html, stacked decorators (opened 2026-12-25); run below
- "a step's sweep replaces only the names it repeats": Y218 (193); run below
- "A test that takes vectors runs once per vector of its sequence": src/testerkit/pytest_plugin/hooks.py, pytest_generate_tests; runs below
- "An error or false assert ends the loop": Y193, Y218 (190, 201); runs below
- "Vectors left over by an early stop are in the results as not started", "a query from Python can list them": src/testerkit/analysis/steps_query.py, StepsQuery.list_vectors_for_run (include_incomplete); Y149
- "show, the run's page and the HTML and PDF reports list them with their values and the reason": src/testerkit/data/measurement_text.py, never_ran_vectors; src/testerkit/cli/runs.py, show; src/testerkit/ui/pages/results/detail.py, _RunData.step_records; src/testerkit/reports/core.py, _load_step_notes
- "in alphabetical order": src/testerkit/data/measurement_text.py, conditions_text
- "A class and its tests multiply": src/testerkit/pytest_plugin/hooks.py, pytest_generate_tests; run below
- "as do a sequence and its steps": Y12; run below
- "A step's sweep replaces the one in the code, on the test and its class": src/testerkit/pytest_plugin/hooks.py, _hoist_testerkit_marks, _code_marks; run below
- "The tests here leave the supply on": examples/02-verify/conftest.py, psu (no teardown)
Runs (copy of examples/02-verify with the eload fixture):
- pytest tests/test_load.py, then testerkit show <run id>: 6 passed, one step, the output under "Vector"
- the same test with the paired list: 3 passed; with lists of two and three values: refused at collection
- the first test with linear in the marker: ten vectors; logarithmic and repeat as on the page: the values given; linear from 0 to 1 by 0.3: refused
- pytest tests/test_loop.py: one test, three measurements
- pytest --sequence rail: 10 passed, one for each vector
- a missed limit at the second of three vectors: the third runs, with and without vectors
- an OSError at the second of three vectors: without vectors the third runs; with vectors the loop ends; in a sequence the run stops, with and without vectors
- a retry after an OSError: one vector without vectors, the whole loop with it
- a fixture made for each test: prepared twice for two vectors, once with vectors
- a swept class: all tests at the first value, then all at the second
- a class swept over temp with a test swept over vin: four vectors for two values of each; the same name on both: refused
- a sequence swept over temp with a step swept over vin: six vectors for two and three values
- a step with a sweep over vin only, on a test and class swept over vin and temp: refused, temp gets no value; with a fixed temp: only the step's values
- a sweep on a call and at the top of a sequence: the steps repeat for each vector
- two stacked parametrize markers: the lower one is the outer loop; two stacked testerkit_sweeps: refused
- a step's sweep over vin: replaces a testerkit_sweeps over vin and load whole, and only vin of two parametrize markers
- the tests of a swept class as steps of a sequence: each step runs both vectors before the next step
- a test with vectors and a sweep of its own, in a sequence swept over temp, in a call swept over temp, and in a swept class without a sequence: runs once for each temp, vectors holds only vin
- a swept class and a test with vectors and a sweep of its own, as a step of a sequence: runs once, vectors holds the combinations of both sweeps (src/testerkit/pytest_plugin/step_code.py, code_layers)
- a false assert at the second of three vectors in a sequence: the loop ends, or the third vector runs when pytest loops; the next step runs
- a profile with a sweep for the step: replaces the step's sweep
- a sweep stopped by a missed limit with on_fail: stop, and by an error: the vector that never ran is in list_vectors_for_run with its value and the reason
