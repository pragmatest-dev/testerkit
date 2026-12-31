# reference/pytest-fixtures
Checked: 80d4cc92
Code:
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/connections.py
- src/testerkit/execution/accessors.py
- src/testerkit/fixtures/manager.py
- src/testerkit/instruments/route_manager.py
- src/testerkit/pytest_plugin/hooks.py
Claims:
- "Scope: test", "Scope: session": src/testerkit/pytest_plugin/__init__.py, each fixture; role fixtures in src/testerkit/pytest_plugin/hooks.py
- "A limit that only the part gives is not in the mapping": src/testerkit/execution/verify.py, _LimitsMapping; src/testerkit/execution/run_scope.py, _resolve_measurement_limit
- "A test that never starts the loop gets an error": src/testerkit/pytest_plugin/__init__.py, vectors
- "the test never loops over them": src/testerkit/pytest_plugin/autouse.py, _testerkit_resolve_connections
- "routes still closed at the end of the test are opened": src/testerkit/pytest_plugin/__init__.py, routes; src/testerkit/instruments/route_manager.py, deactivate_all
- `inputs`, `outputs`, `configure`, `run` and the change detection (Y395, Y410): src/testerkit/pytest_plugin/__init__.py; src/testerkit/execution/harness.py, Context, _Values; tests/test_pytest_plugin/test_context_fixtures.py, test_unknown_names.py
