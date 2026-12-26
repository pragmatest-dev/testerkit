# profiles/policies
Checked: 1f2d21bd
Code:
- src/testerkit/models/project.py
- src/testerkit/models/test_config.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/identity.py
- src/testerkit/execution/profiles.py
- src/testerkit/execution/audit.py
- src/testerkit/execution/_git.py
- src/testerkit/instruments/lifecycle.py
- src/testerkit/matching/service.py
- src/testerkit/prompts/core.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y93, Y124, Y202, Y207, Y218 (6), Y223, Y260
Claims:
- "any phase can have any of these policies", "One you don't mention keeps its default": src/testerkit/models/project.py, PhasePolicy.setting, DEFAULT_ON
- "in most cases before the test starts": src/testerkit/pytest_plugin/phase_check.py, check_launch; the exceptions are verify_limit_configured and measurements_linked_to_spec, checked at a step
- "the run waits for your answer", "an empty answer", "`CI`": src/testerkit/prompts/core.py, _ask_interactively, _ask_at_terminal_or_relay; src/testerkit/execution/identity.py, resolve_serial, resolve_fixture_serial; src/testerkit/execution/profiles.py, the required_inputs resolver
- "`development` never asks for serial numbers": src/testerkit/pytest_plugin/helpers.py, identity_prompts_allowed
- "the unit doesn't report its own": src/testerkit/execution/identity.py, resolve_serial
- "makes its step errored, unless you removed the limit on purpose with `null`", "saves the reading as done": src/testerkit/execution/verify.py, _require_limit, _record_unjudged, _perform_verify
- "any file in git has uncommitted changes", "the YAML files the run uses": src/testerkit/execution/_git.py, commit_problems; src/testerkit/pytest_plugin/phase_check.py, _loaded_files
- "the message names the step", "A step that the sequence or profile skips doesn't count": src/testerkit/pytest_plugin/hooks.py, _check_launch
- "past due or not recorded, or TesterKit can't tell which instrument it is": src/testerkit/instruments/lifecycle.py, calibration_problems; src/testerkit/execution/phase_policy.py, enforce_calibration
- "there you get a warning and the run continues": src/testerkit/pytest_plugin/run_instruments.py, connect_before_step_one, _judge_calibration (only the roles known before the first step)
- "fixtures with `serialized: true`": src/testerkit/models/test_config.py, FixtureDefinition.serialized
- "makes its step failed": src/testerkit/execution/audit.py, audit_traceability; src/testerkit/pytest_plugin/hooks.py, _audit_traceability
- "If no part is selected, the run doesn't start": src/testerkit/pytest_plugin/phase_check.py, check_launch
- the instrument coverage check and the gaps it misses: src/testerkit/matching/service.py, _band_findings, _build_operating_point, _range_point; src/testerkit/pytest_plugin/phase_check.py, _band_problems
- "outside `development`, the run doesn't start", "you can't turn it off": src/testerkit/pytest_plugin/phase_check.py, check_launch, _mock_problems
- "stops the run at that step": src/testerkit/pytest_plugin/run_instruments.py, _refuse_mocked_role
- "A characteristic that none of the station's instruments can measure isn't reported": src/testerkit/matching/service.py, match_capabilities (missing); src/testerkit/pytest_plugin/phase_check.py, _band_problems
Runs (a project with the sequence power_board, the profile line in production, and simulated drivers of its own):
- pytest -v --test-profile line --uut-serial PB-1: 4 passed
- the same without a serial number and without a terminal: prints the question and waits; with CI=1: refused
- the same with -k rail: refused, "steps were left out: input_current"; with a `skip:` in the profile: runs, 1 skipped
- the same with --mock-instruments --auto-confirm: refused, both named
- the same with a changed sequence file: refused, "sequences/power_board.yaml is changed"
- the same with no limit for i_in: step errored; in characterization with verify_limit_configured off: passed; with a limit in the test code and `i_in: null` in the sequence: passed
- required input work_order missing with CI=1: refused; with --work-order W1: passed
- calibration date in the past: refused before the first step; with instrument("dmm") in the test: warning, passed
- `mock: true` on a station instrument: refused; with instrument("dmm") in the test: stopped at that step, run saved as terminated
- serialized fixture without a number, CI=1: refused
- development with unit_serial_recorded on, no serial number: refused without asking
- measurements_linked_to_spec with a part and unlinked readings: steps failed, run failed
- bands_covered: no part: refused; `conditions` at 100 kHz with bands to 10 kHz: refused; `freq` against `frequency`: warning, passed; a general range on the signal: passed; 1 to 15 kHz: passed; the condition in the characteristic's `bands`: passed
