# reference/run-config-file
Checked: d3a8a21b
Code:
- src/testerkit/execution/run_config.py
- src/testerkit/models/run_config.py
- src/testerkit/pytest_plugin/run_config.py
Decisions: none
Claims:
- options: pytest_plugin/run_config.py, _OVERRIDE_FLAGS
- only the mock option that was given is listed: pytest_plugin/run_config.py, overrides_given
- kinds and sources: models/run_config.py
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- run_config.json of a run with mock_instruments: true in testerkit.yaml
