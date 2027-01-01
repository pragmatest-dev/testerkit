# configuration/validation
Checked: d23454b9
Code:
- examples/07-profiles
- src/testerkit/cli/validate.py
- src/testerkit/cli/validate_profiles.py
- src/testerkit/cli/validate_discovered.py
- src/testerkit/validation.py
- src/testerkit/config_errors.py
- src/testerkit/store.py
- src/testerkit/models/config_problem.py
- src/testerkit/models/project.py
- src/testerkit/models/sequence.py
- src/testerkit/models/test_config.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/cli/station.py
- src/testerkit/cli/fixture.py
Decisions: Y71, Y126, Y143, Y215
Claims:
- "The earlier a mistake is reported ...": owner rule in the redesign log
- 'min' and 'low': src/testerkit/models/test_config.py, _WRONG_LIMIT_KEYS
- "stops before the first test": src/testerkit/pytest_plugin/hooks.py, pytest_configure, and the collector that calls load_sequence
- "The list commands still work": Y143; src/testerkit/store.py, scan_stations, scan_sequences, scan_parts, scan_fixtures, scan_catalog_entries
- folders, files skipped, drivers, pins and roles, exit code, --json: src/testerkit/cli/validate.py, _validate_project, _check_station_roles, _check_fixture_fits, validate; src/testerkit/store.py, definition_files
- default_profile, a role the test does not take, an unknown connection: src/testerkit/cli/validate.py, _check_default_profile, _fixture_connections; src/testerkit/execution/sequence.py, _check_test_arguments, _roles_not_taken, _named_nowhere, _check_connections; tests/test_cli/test_validate_project.py
- profile checks: src/testerkit/cli/validate_profiles.py, check_profile_file, settings_problems, _against_sequence; src/testerkit/cli/validate_discovered.py; tests/test_execution/test_validate_profiles.py
- "a phase that refuses the run" passes: src/testerkit/pytest_plugin/phase_check.py, check_launch is made at the run only
- notes for mock instruments and auto-confirm: src/testerkit/cli/validate_profiles.py `_stand_in_notes`; the rule is `allows_stand_ins` in src/testerkit/execution/phase_policy.py
- notes where pytest is set up: src/testerkit/cli/validate_discovered.py `_pytest_settings`
- "A mistake in testerkit.yaml ends the check there": Y215; src/testerkit/cli/validate.py, _project_problem
- warnings, in the terminal and as data: src/testerkit/cli/validate.py, _validate_project, _written_name_warnings, _range_name_warnings; src/testerkit/models/config_problem.py, FileWarning; tests/test_cli/test_validate_project.py, tests/test_mcp_project_actions.py
- the note on a partly connected characteristic (#428): src/testerkit/cli/validate.py, _partly_connected_notes; src/testerkit/models/config_problem.py, FileNote; tests/test_cli/test_validate_project.py
- the parts of a message: src/testerkit/config_errors.py, ConfigError; "(and 2 more)": src/testerkit/models/config_problem.py, config_error_from_validation
- retired keys: Y71; src/testerkit/models/test_config.py, _reject_old_fixture_keys; src/testerkit/models/project.py, ProfileConfig; src/testerkit/models/sequence.py
- hardware checks: Y126; src/testerkit/cli/station.py, station_check; src/testerkit/cli/fixture.py, fixture_check
- the fix for an unknown setting: src/testerkit/models/sequence.py, _unknown_key_fix
Runs (copies of examples/07-profiles, without its profiles for the output of the command):
- a sweep name the test lacks, [] as a sweep, an argument with no value: src/testerkit/validation.py; the empty sweep and the warning run through testerkit validate
- refused values: src/testerkit/models/capability.py and the tests of each model (tests/test_models)
- min: in a sequence: the output on the page; pytest prints a traceback, then the message; with the profiles, they fail too, with the sequence's message
- a broken unused station, part, asset, profile: pytest stops; a broken unused sequence, instrument definition, fixture: 6 passed
- a repeated setting, three unknown settings, wrong YAML, a retired fixture key: the messages described
- testerkit.yaml with an unknown setting: only that file is reported, exit code 1
- an asset without a serial number, an asset, a station and a sequence that are not valid YAML: that file fails, the others are still checked, also with --json
- validate in tests/: "No YAML files found.", exit code 0
- default_station: bench_99, and a limit with an unknown characteristic: validate OK; pytest stops, or the step errors
- a print in the drivers module appears during validate
- TCP/IP addresses with no instrument behind them: validate OK
- limit:, max_retrys: and lo: in a step: the nearest name and the settings of the step or entry; with a fix, the message covers the last two E lines
Open issues that change this page: #153, #156, #174, #285
