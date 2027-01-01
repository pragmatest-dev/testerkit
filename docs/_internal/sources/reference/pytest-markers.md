# reference/pytest-markers
Checked: 644d438b
Code:
- src/testerkit/pytest_plugin/markers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/autouse.py
- src/testerkit/models/test_config.py
- src/testerkit/execution/connections.py
- src/testerkit/execution/mocks.py
Claims:
- "`image`": src/testerkit/models/test_config.py, PromptConfig.image
- "A test can have each marker once": src/testerkit/pytest_plugin/markers.py, enforce_no_inline_stacking
- "Limits from the class and from the test are combined": src/testerkit/pytest_plugin/autouse.py, limits_of
- "stops pytest with an INTERNALERROR": src/testerkit/pytest_plugin/autouse.py, limits_of (seen in a run)
- retry arguments: src/testerkit/models/test_config.py, RetryConfig
- "The attribute is put back after the test": src/testerkit/execution/mocks.py, install_mocks
- prompt keys: src/testerkit/models/test_config.py, PromptConfig

- `testerkit_params`: `_marker_params`, `_params_not_swept` and `pytest_pycollect_makeitem` in `pytest_plugin/hooks.py`. Run on 2026-12-26: one function, a sweep of the same argument, an unknown argument, a class (doesn't work), two on one function (allowed), and a sequence step with and without `params`. A module's or a class's marker and the saved inputs without a sequence: `tests/test_execution/test_params_plain.py` (#284).
