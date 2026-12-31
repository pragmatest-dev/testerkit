# data/run-configuration
Checked: 9ca1bf40
Code:
- src/testerkit/models/run_config.py
- src/testerkit/execution/run_config.py
- src/testerkit/execution/_git.py
- src/testerkit/pytest_plugin/run_config.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/models/project.py
- src/testerkit/data/retention.py
- src/testerkit/execution/redaction.py
Decisions: phases-design rules 8 and 12, Y50 (why the file exists: no recorded reason, asked of the owner)
Claims:
- the Configuration tab compares it with git: src/testerkit/config_versions.py, load_run_configuration
- "names the files and settings": src/testerkit/pytest_plugin/run_config.py, build_run_config
- the `source` words: src/testerkit/execution/_git.py, _file_source_kind; src/testerkit/execution/run_config.py, inline_section
- "once for all runs that used it": src/testerkit/execution/run_config.py, store_section
- the launch settings: src/testerkit/pytest_plugin/run_config.py, _OVERRIDE_FLAGS; src/testerkit/execution/run_config.py, ENV_ALLOWLIST
- "saved with their default": src/testerkit/models/project.py, PhasePolicy.complete
- "Two runs with the same `config_hash`": src/testerkit/models/run_config.py, RunConfigManifest.config_hash
- "deletes `run_config.json` even if you keep the run": src/testerkit/data/retention.py, _prune_files_ref_aware (no run file links to it)
- "A run is in `development` unless", "refuse to start it": src/testerkit/pytest_plugin/helpers.py, requested_test_phase, _decide_phase_rules; src/testerkit/pytest_plugin/phase_check.py
- "takes these secrets out": src/testerkit/execution/redaction.py, redact_section, redact_value, FREE_FORM_KEYS; called in src/testerkit/execution/run_config.py and src/testerkit/pytest_plugin/run_config.py
Runs:
- pytest --test-profile production, SN001 and SN002 (copy of examples/07-profiles with simulated drivers, in git): the sections, the overrides and the equal hashes
- the same with an uncommitted sequence and TESTERKIT_MOCK_INSTRUMENTS=1, with --rehearse, and outside git: modified, env_launch, requested/phase, unknown
- testerkit data prune --store files with the clock 100 days ahead: the five run_config.json files go, the runs and _sections stay
- a station with a password, an apiKey, a bearer token, a GitHub token and a key named keyword in mock_config, and an address with user and password: the first four [redacted], keyword kept, the address with REDACTED:REDACTED in files/_sections
