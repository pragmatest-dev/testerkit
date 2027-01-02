# reference/python-context
Checked: 80d4cc92
Code:
- src/testerkit/execution/harness.py
- src/testerkit/pytest_plugin/__init__.py
Claims:
- every member: src/testerkit/execution/harness.py, Context
- "Any other level raises UsageError": src/testerkit/execution/harness.py, Context._writes_run_record
- "the limit verify would use right now": src/testerkit/execution/harness.py, _Limits; src/testerkit/execution/run_scope.py, _resolve_measurement_limit
- "context.fixture": src/testerkit/execution/harness.py, Context.fixture; src/testerkit/pytest_plugin/__init__.py, _fixture_config_for
- `inputs`, `outputs`, `configure`, `run` and the change detection (Y395, Y410): src/testerkit/pytest_plugin/__init__.py; src/testerkit/execution/harness.py, Context, _Values; tests/test_pytest_plugin/test_context_same_things.py, test_unknown_names.py
