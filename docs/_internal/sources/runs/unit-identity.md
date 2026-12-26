# runs/unit-identity
Checked: 67b1c66c
Code:
- src/testerkit/execution/identity.py
- src/testerkit/execution/uut_provider.py
- src/testerkit/execution/site_runner.py
- src/testerkit/execution/metadata.py
- src/testerkit/execution/profiles.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/models/project.py
- src/testerkit/models/local_state.py
- src/testerkit/prompts/core.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/analysis/metrics.py
- src/testerkit/cli/runs.py
- src/testerkit/ui/shared/services.py
- src/testerkit/ui/pages/uuts/list.py
Decisions: Y31, Y32, Y33, Y61, Y66, Y83, Y108, Y177, Y178, Y179, Y180, Y223
Claims:
- "It never suggests an earlier number", with its reason: Y33; src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial (asks without field=); src/testerkit/models/local_state.py, LocalState
- order for the serial number, "If it differs from the serial number you give", "a wrong one is accepted": src/testerkit/execution/identity.py, resolve_serial
- order for part number and revision: src/testerkit/pytest_plugin/helpers.py, _choose_part; src/testerkit/execution/metadata.py, build_run_metadata
- "Without part files, the two variables are ignored": src/testerkit/pytest_plugin/helpers.py, _choose_part (returns before it reads the variables)
- "If several part files fit, development refuses the start instead of asking": src/testerkit/pytest_plugin/helpers.py, _choose_part, identity_prompts_allowed
- lot number: src/testerkit/execution/profiles.py, RUN_COLUMN_OPTIONS, install_session_inputs; Y180
- "TesterKit connects the unit before the first test and reads the number": src/testerkit/pytest_plugin/hooks.py, _resolve_serials, _connect_unit
- "With simulated instruments the unit is simulated too, and reports nothing": src/testerkit/execution/identity.py, connect_unit_driver, read_reported_identity
- "or from the part number or revision in the part file": src/testerkit/execution/identity.py, check_reported_part; Y178
- "By default, all except development do": src/testerkit/models/project.py, DEFAULT_ON
- "Turned on for development, which never asks": src/testerkit/pytest_plugin/helpers.py, identity_prompts_allowed
- "An empty answer refuses the start": src/testerkit/execution/identity.py, resolve_serial
- "a build server": src/testerkit/prompts/core.py, _in_ci; src/testerkit/pytest_plugin/helpers.py, ask_identity
- "do offer earlier answers": src/testerkit/prompts/core.py, ask, _recent_values; Y33
- "the value stays empty", "you can recognize these runs": src/testerkit/execution/metadata.py, build_run_metadata; Y223
- "a retest counts as another unit": src/testerkit/analysis/measurements_query.py, _YIELD_SQL; src/testerkit/analysis/metrics.py, _yield_by_position
- "list of units" (those with a serial number): src/testerkit/ui/shared/services.py, uuts_from_runs
- several sites, one --uut-serial refused, one question per site: src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial; src/testerkit/execution/uut_provider.py, CLIUUTProvider.parse_serials; Y179
- "--uut-serials must name every site": src/testerkit/pytest_plugin/phase_check.py, _serial_problems
- "only its site has no run": src/testerkit/pytest_plugin/hooks.py, _resolve_serials in the site's own process; src/testerkit/execution/site_runner.py, _build_site_env
- "Keep --uut-serials out of addopts": src/testerkit/execution/site_runner.py, _build_child_cmd (removes only typed arguments); src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial (returns when the option is set)
- "where the identity came from": src/testerkit/execution/metadata.py, build_run_metadata; Y108
Runs (copies of the examples and small new projects, each with its own data folder):
- pytest tests/test_rail.py::test_rail_within_spec (02-verify) with SN001 twice, SN002 and no serial, then testerkit runs: the output on the page
- the same with a serial of only spaces: saved empty
- list of units and yield for these runs: two units listed; each run without a serial counted as a unit
- pytest --test-phase production in a terminal, answered PB-0001: the output on the page, lines left out
- the same with an empty answer, and with CI set: refused, no run
- unit_serial_recorded: false for production: run saved with an empty serial; true for development: refused without a question
- serial, part number, revision and lot as options and as variables, with and without part files and a lot required input: as in the table
- a lot, a part number and a serial asked twice: the first two show the earlier answer, the serial doesn't
- a part file with a driver: serial reported and not asked, in production and development; a different one given, another part number, another revision: refused; the unit reports nothing: asked; mock instruments: nothing reported, source config
- two sites (12-parallel-sites and a new project): serials by site name, two runs; none given in development, two runs with empty serials; one --uut-serial: refused; one number for both: accepted; one missing: refused
- two sites in production: asked for left, then right, before a unit connects; right reports a different number: no run for right, left passed
- two sites with --uut-serials in addopts, in development and production: two runs with empty serials; the same with --uut-serials typed as well: still empty; typed with none in addopts: saved
