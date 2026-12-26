# reference/python-harness
Checked: 644d438b
Code:
- src/testerkit/execution/harness.py
- src/testerkit/execution/vectors.py
- src/testerkit/models/test_config.py
Claims:
- "Without it, nothing is saved": src/testerkit/execution/harness.py, TestHarness.measure
- what test_fn returns: src/testerkit/execution/harness.py, TestHarness._record_result, _infer_measurement_name
- "again up to max_retries times while the outcome isn't passed": src/testerkit/execution/harness.py, TestHarness.run_with_retry
- vectors forms: src/testerkit/execution/vectors.py, expand_vectors
