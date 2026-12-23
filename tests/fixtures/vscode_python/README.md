# VS Code's pytest plugin

An unchanged copy of the pytest plugin that the Python extension for VS Code loads into a run
(`python_files/vscode_pytest/`), so tests run against the real one. Copyright (c) Microsoft
Corporation, MIT License: see `LICENSE.txt`. It is not part of the TesterKit package.

- Extension version: 2026.14.0
- Used by `tests/test_pytest_plugin/test_vscode_results.py`

To update it, copy `vscode_pytest/` and `LICENSE.txt` from a newer extension
(`~/.vscode/extensions/ms-python.python-<version>/`) and change the version above. Do not edit
the copy.
