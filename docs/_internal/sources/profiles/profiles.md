# profiles/profiles
Checked: 1f2d21bd
Code:
- src/testerkit/models/project.py
- src/testerkit/models/test_config.py
- src/testerkit/execution/profiles.py
- src/testerkit/execution/profile_steps.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/data/schemas.py
- src/testerkit/analysis/runs_query.py
Decisions: Y7, Y17, Y18, Y73, Y79, Y90, Y96, Y97, Y118, Y119, Y120, Y127, Y132, Y201, Y223
Claims:
- "saves the profile's name with each run": src/testerkit/data/schemas.py, column profile_id; filter in src/testerkit/analysis/runs_query.py, RunsQuery.list_recent
- "except where a profile sets its own value", "Everything the profile doesn't mention comes from the sequence", "A limit is replaced whole": src/testerkit/execution/profile_steps.py, override_step
- "a sequence can't set it" (phase): src/testerkit/models/test_config.py, SequenceConfig (no such key, extra keys refused)
- "A profile can also set limits for tests that run without a sequence": src/testerkit/models/project.py, ProfileConfig; src/testerkit/execution/profile_steps.py, discovered_entry
- "more input voltages", "a step to skip": src/testerkit/models/project.py, ProfileStep.sweeps, ProfileStep.skip
- "whether to stop at the first failure": src/testerkit/models/project.py, ProfileConfig.on_fail
- "which stations it may run on: on any other, the run doesn't start": src/testerkit/execution/profiles.py, validate_phase_wiring
- "which fixture it uses": src/testerkit/models/project.py, ProfileConfig.fixture
- "it can't add one or move it": src/testerkit/execution/profile_steps.py, check_profile_steps, apply_profile_steps; src/testerkit/models/project.py, _check_step_fields
- "it can name the phase": src/testerkit/models/project.py, ProfileConfig.test_phase (optional)
- "it can't change the phase's policies": src/testerkit/models/project.py, ProfileConfig (no such keys), ProjectConfig.phases
- "used unless you name another or ask for none", "It doesn't choose one for you, even when there's only one": src/testerkit/execution/profiles.py, resolve_default_profile
- "lists the ones you could have picked at the start of its output": src/testerkit/pytest_plugin/hooks.py, pytest_report_header
- "you can still choose a sequence", "a default one for the project": src/testerkit/pytest_plugin/helpers.py, _choose_sequence
Runs (a project with the sequence and both profiles of the page, and simulated drivers of its own):
- pytest -v --test-profile line --uut-serial PB-0001: phase production, rail at 3 input voltages and input_current, 4 passed
- pytest -v --test-profile lab --uut-serial PB-0001: phase development, rail at 5 input voltages, 6 passed
- the same two with a rail of 3.22 V: lab passed; line failed, "v_rail = 3.22 V fails limit 3.234 ≤ v_rail ≤ 3.366 V"
- default_profile: lab, no flag: lab used; with --no-test-profile: no profile and no sequence
- no flag and no default: "no profile (available: lab, line — use --test-profile <name>)"; with only line.yaml present: the same, with line alone in the list
- no profile and no sequence, rail of 3.22 V: 2 passed, run saved as done, no limit checked
- no profile, --sequence power_board or default_sequence: the sequence runs with its own limits
- v_rail: {low: 3.234} in the profile, rail of 3.9 V: passed
- stations: [other] in the profile, on station bench: refused before the first step
- a step in the profile that the sequence doesn't have: refused
- skip on input_current: skipped; on_fail: stop with a failing rail: the rest not started
- verify_limit_configured in the profile, test_phase in the sequence: refused
- a profile without sequence that sets the limits of test_rail, rail of 3.22 V: test_rail failed
- a profile without test_phase: saved as development
