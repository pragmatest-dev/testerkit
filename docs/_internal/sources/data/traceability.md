# data/traceability
Checked: 9edc7f8b
Code:
- src/testerkit/execution/metadata.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/_git.py
- src/testerkit/environment.py
- src/testerkit/models/instrument.py
- src/testerkit/data/schemas.py
- src/testerkit/execution/instrument_events.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y58, Y42, Y43, Y108, Y109, phases-design rules 3 and 4 (environment capture: no recorded reason, asked of the owner)
Claims:
- the measurement table: src/testerkit/data/schemas.py, _MEASUREMENT_STRUCT; src/testerkit/execution/run_scope.py, _auto_traceability
- `uut_identity_source`: src/testerkit/execution/metadata.py, build_run_metadata
- the instrument table, `identity_source`, `cal_source`, "no serial number or calibration from your files": src/testerkit/models/instrument.py, InstrumentRecord; src/testerkit/pytest_plugin/run_instruments.py, build_instrument_records
- `operator_id`: src/testerkit/pytest_plugin/hooks.py, --operator
- "ends in `-dirty`": src/testerkit/execution/_git.py, get_git_commit, commit_problems; src/testerkit/pytest_plugin/__init__.py, _open_run
- "on by default in each phase except `development`": src/testerkit/models/project.py, DEFAULT_ON
- the environment: src/testerkit/environment.py, capture_environment
Runs:
- pytest --test-profile production --uut-serial SN001 --fixture-serial FX-01 --operator jlee --station-serial BENCH-01-A (copy of examples/07-profiles with simulated drivers and asset files): both tables
- the same with a changed sequence: the production run does not start, a development run has -dirty; with mocks: mocked true, no serial number, cal_source none; without a serial: empty, config
