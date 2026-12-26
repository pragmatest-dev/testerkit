# profiles/set-up-a-phase
Checked: 1f2d21bd
Code:
- src/testerkit/models/project.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/execution/_git.py
- src/testerkit/execution/run_config.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/identity.py
- src/testerkit/prompts/core.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/pytest_plugin/run_config.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/data/schemas.py
- src/testerkit/api/models.py
- src/testerkit/ui/pages/launch.py
- src/testerkit/client.py
Decisions: Y93, Y124, Y205, Y223, Y260
Claims:
- "With nothing under it, it is complete", "you write only what you want to change": src/testerkit/models/project.py, PhasePolicy.setting
- "where it comes from", "names a default policy that you turned off": src/testerkit/execution/phase_policy.py, banner_lines, RequirementInForce.source
- the ways to name a phase: src/testerkit/pytest_plugin/helpers.py, requested_test_phase; src/testerkit/api/models.py, LaunchRequest
- "the form can only switch the profile's phase to a rehearsal or `development`": src/testerkit/ui/pages/launch.py, launch_page (Run as offers the profile's phase, a rehearsal and development)
- "saved in the phase it asked for, or it doesn't start", and the reason: Y223; src/testerkit/pytest_plugin/helpers.py, _decide_phase_rules
- the message for an undeclared phase: src/testerkit/execution/phase_policy.py, check_phase_name
- "listed together, each with its fix": src/testerkit/pytest_plugin/phase_check.py, check_launch
- "Calibration is the exception": src/testerkit/pytest_plugin/run_instruments.py, connect_before_step_one; src/testerkit/execution/phase_policy.py, enforce_calibration
- "Which policies were on, defaults included": src/testerkit/pytest_plugin/run_config.py, build_run_config (every phase completed with its defaults)
- "read at launch and hold for the whole run": src/testerkit/pytest_plugin/helpers.py, phase_rules
- "The facts the policies check, also when one is off": src/testerkit/data/schemas.py (serial numbers, git_commit, spec_ref, inputs, limits, the instruments' cal_due); src/testerkit/pytest_plugin/__init__.py ("-dirty" on the commit when files were not committed); src/testerkit/pytest_plugin/run_config.py, build_run_config (sequence, station, part, overrides)
- "doesn't say whether it came from `verify` or from `measure`": src/testerkit/execution/verify.py, _record_unjudged
- "sent inside a launch request": src/testerkit/pytest_plugin/phase_check.py, check_launch
- "`--no-sequence` leaves out every step": src/testerkit/pytest_plugin/phase_check.py, _steps_left_out
- "A fake written in Python is not seen": src/testerkit/pytest_plugin/phase_check.py, _mock_problems (reads only settings, station roles and `mocks:`)
- "the run waits for one": src/testerkit/execution/identity.py, resolve_serial; src/testerkit/prompts/core.py
- "Results sent by another program carry the phase as a label": src/testerkit/client.py, _warn_on_unknown_phase
Runs (a project with the sequence power_board, the profile line in production, and simulated drivers of its own):
- pytest -v --test-profile line --uut-serial PB-0001: the output on the page, 4 passed
- pytest -v --sequence power_board --test-phase producton --uut-serial PB-0001: refused, "did you mean 'production'?"; with validation: refused without a suggestion; with --collect-only too
- pytest -v --sequence power_board --test-phase characterization --uut-serial PB-0001: the header on the page, 4 passed
- pytest -v --test-profile line --uut-serial PB-0001 --mock-instruments --auto-confirm -k rail: the refusal on the page, no run saved; with --collect-only: the tests are listed
- calibration date in the past: refused on its own before the first step, no run saved
- changed sequence file: refused; a new notes.txt that is not in git: 4 passed
- --no-sequence with default_sequence set, in production: refused; without default_sequence: the run starts
- `mocks:` on a step of the sequence: refused, the step named
- no serial number and CI=1: refused; without CI: waits (run for the page policies)
- TesterKitClient.start_run with an undeclared phase: a warning
- the saved run_config.json and its project section: every phase with all its policies, and the requested phase
