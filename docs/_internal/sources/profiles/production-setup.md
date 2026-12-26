# profiles/production-setup
Checked: 1f2d21bd
Code:
- src/testerkit/models/project.py
- src/testerkit/models/test_config.py
- src/testerkit/models/asset.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/execution/identity.py
- src/testerkit/execution/profiles.py
- src/testerkit/execution/verify.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/instruments/loader.py
- src/testerkit/cli/instrument.py
Decisions: Y32, Y61, Y181, Y182, Y198, Y202, Y223, Y260
Claims:
- "The policies come from declaring a phase, whatever you call it": src/testerkit/models/project.py, PhasePolicy.setting
- "These two are off unless you turn them on": src/testerkit/models/project.py, DEFAULT_ON
- "With any of these, the run doesn't start": src/testerkit/pytest_plugin/phase_check.py, _mock_problems
- where the serial number comes from, "a different number given as well stops the run", "doesn't check the format": src/testerkit/execution/identity.py, resolve_serial
- "saved as the run's operator", "records the login name": src/testerkit/execution/profiles.py, RUN_COLUMN_OPTIONS, fill_operator
- "its answer is saved with the run": src/testerkit/execution/profiles.py, record_required_inputs
- "has an option of its own": src/testerkit/execution/profiles.py, required_input_key_to_cli_flag
- the order of the questions: src/testerkit/execution/profiles.py, required_input_stages; src/testerkit/pytest_plugin/hooks.py, _resolve_serials
- "TesterKit finds the asset file by that definition and the serial number": src/testerkit/instruments/loader.py, apply_asset_calibration
- "has nothing to check": src/testerkit/execution/identity.py, resolve_fixture_serial
- "Commit that change too" (asset files are among the checked files): src/testerkit/pytest_plugin/phase_check.py, _loaded_files
- "Most of what can be missing stops the rehearsal before the first step": src/testerkit/pytest_plugin/phase_check.py, check_launch; src/testerkit/pytest_plugin/run_instruments.py, connect_before_step_one
- "A verify without a limit shows up later, as an errored step": src/testerkit/execution/verify.py, _require_limit
Runs (the example project of the topic with the files of the page, and simulated drivers of its own):
- the rehearsal before the commit: refused, the changed files named
- pytest -v --test-profile line --rehearse in a terminal after the commit: the questions and the output on the page, 4 passed
- the rehearsal with every answer in the command: 4 passed
- without a git repository: refused, "not in a git repository with a commit"; with files_committed: false: 4 passed
- the same without --rehearse: phase 'production', 4 passed; testerkit runs lists it as production
- pytest -v --test-profile line in a terminal: the questions on the page in that order, 4 passed (after the first run a question also offers recent answers)
- CI=1 with an answer left out (operator_id, fixture serial, unit serial): refused each time
- testerkit asset cal dmm --due 2026-06-01: the file changed; uncommitted: refused; committed: the calibration message on the page, no step run
- testerkit export <run id> -f csv: columns operator_id and run_input_work_order hold the answers
- no fixture in the profile, and a fixture without serialized: the run starts without asking
Not run: a unit that reports its own serial number, and a barcode scanner (read in the code only).
- mock_instruments: true in testerkit.yaml: refused, "mock instruments are on (mock_instruments in testerkit.yaml)"
- testerkit asset cal dmm --due 2036-01-01: only cal_due changes
