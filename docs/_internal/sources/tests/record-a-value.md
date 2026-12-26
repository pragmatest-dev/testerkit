# tests/record-a-value
Checked: 9edc7f8b
Code:
- examples/02-verify/conftest.py
- src/testerkit/execution/harness.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/run_scope.py
- src/testerkit/pytest_plugin/__init__.py
Decisions: none
Claims:
- "Can it fail the test?": tests/measurements and tests/inputs-and-outputs, sources; runs below
- "verify takes numbers only", the message: run below
- "It takes numbers only, too" (measure): src/testerkit/execution/run_scope.py, RunScope.measure; run below
- "It controls no instrument": src/testerkit/execution/harness.py, Context.configure
- "stream adds one sample, with its time", "doesn't link it to the test": src/testerkit/execution/harness.py, Context.stream; runs below
- "using a name twice in the same vector is an error": src/testerkit/execution/run_scope.py, _guard_duplicate; run below
- "The readings of a station's instruments are recorded without it": runs in tests/stream-a-signal
Runs:
- copy of examples/02-verify with powered_psu: pytest tests/test_rail_report.py, then testerkit show <run id>: the output on the page, no line for v_rail_log
- the same with the multimeter at 3.12 V: v_rail saved, test failed
- channels.query("v_rail_log"): the samples, with sampled_at
- verify and measure with a text, measure with a list: errored
- stream with the same name in two tests of one run: the second continues the count
- verify twice with one name in a test: errored, DuplicateMeasurementError; once per vector in a vectors loop: accepted
