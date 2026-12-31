# reference/python-context
Checked: 80d4cc92
Code:
- src/testerkit/execution/harness.py
- src/testerkit/pytest_plugin/__init__.py
Claims:
- every member: src/testerkit/execution/harness.py, Context
- "Any other level raises UsageError": src/testerkit/execution/harness.py, Context._writes_run_record
- "A limit in the verify call is not found": src/testerkit/execution/harness.py, Context.get_limit
- `inputs`, `outputs`, `configure`, `run` and the change detection (Y395, Y410): src/testerkit/pytest_plugin/__init__.py; src/testerkit/execution/harness.py, Context, _Values; tests/test_pytest_plugin/test_context_fixtures.py, test_unknown_names.py
