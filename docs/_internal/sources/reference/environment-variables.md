# reference/environment-variables
Checked: 80d4cc92
Code:
- src/testerkit/execution/profiles.py
- src/testerkit/prompts/core.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/data/data_dir.py
- src/testerkit/data/files/_backend.py
- src/testerkit/data/_daemon_lifecycle.py
- src/testerkit/data/read_models.py
- src/testerkit/models/data_options.py
- src/testerkit/instruments/locks.py
- src/testerkit/cli/forward_cmd.py
- src/testerkit/cli/runs.py
- src/testerkit/data/channels/store.py
Claims:
- "any other value turns this off": src/testerkit/execution/profiles.py, mock_instruments_default
- "`stop` stops the run at every prompt": src/testerkit/prompts/core.py, auto_confirm_mode
- CI: src/testerkit/prompts/core.py, in_ci, _ask_interactively
- part number and revision need a part file: src/testerkit/pytest_plugin/helpers.py, _choose_part (#114)
- `--no-test-profile` doesn't switch the variable off: src/testerkit/execution/profiles.py, resolve_default_profile (#361)
- dates read as UTC: src/testerkit/cli/runs.py
- "A phase that conflicts with the one in the profile is an error": src/testerkit/pytest_plugin/helpers.py, requested_test_phase
- TESTERKIT_HOME: src/testerkit/data/data_dir.py, resolve_data_dir; src/testerkit/instruments/locks.py
- Tuning defaults: src/testerkit/data/_daemon_lifecycle.py; src/testerkit/data/read_models.py; src/testerkit/models/data_options.py, resolve_orphan_timeout
- TESTERKIT_CHANNELS_SYNC_PUSH: src/testerkit/data/channels/store.py, ChannelStore
