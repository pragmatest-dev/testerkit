# profiles/rehearsals
Checked: 1f2d21bd
Code:
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/execution/run_config.py
- src/testerkit/models/project.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/runs.py
- src/testerkit/api/models.py
- src/testerkit/api/runner.py
- src/testerkit/ui/pages/launch.py
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/ui/pages/results/list.py
Decisions: Y223, Y251, Y260; phases-design rules 7 and 8
Claims:
- "held to the policies of the phase you or its profile names, but is saved as development": src/testerkit/pytest_plugin/helpers.py, _decide_phase_rules; src/testerkit/execution/phase_policy.py, PhaseRules
- the reason (run a production profile without it counting): Y223
- the table, "refused", "allowed": src/testerkit/pytest_plugin/phase_check.py, check_launch, _mock_problems (they read rules_phase, not the saved phase)
- the header lines: src/testerkit/pytest_plugin/helpers.py, phase_line; src/testerkit/execution/phase_policy.py, banner_lines, rehearsal_line
- "`development` has none unless you turn them on": src/testerkit/models/project.py, PhasePolicy.setting
- "you're asked for one, as in production": src/testerkit/pytest_plugin/helpers.py, identity_prompts_allowed
- "the only phase you can switch a profile to", "for one launch", "refuses these two switches for `line` when they come from a file or an environment variable": src/testerkit/pytest_plugin/helpers.py, requested_test_phase, typed_option, _decide_phase_rules
- "or set it in the launch request": src/testerkit/api/models.py, LaunchRequest; src/testerkit/api/runner.py, which puts both on the run's command line
- "also saves the phase it rehearsed": src/testerkit/execution/run_config.py, read_rehearsal; src/testerkit/cli/runs.py, the show command; src/testerkit/ui/pages/results/detail.py
- "leave them out when the data you're looking at includes measurements from another phase": src/testerkit/analysis/measurements_query.py, MeasurementsQuery._effective_phase, other_phase_in_view
- "A list of runs shows only development": src/testerkit/cli/runs.py, the runs command; src/testerkit/ui/pages/results/list.py
- "works out for each phase separately": src/testerkit/analysis/measurements_query.py, _YIELD_SQL (first_runs is partitioned by phase)
- the labels of "Run as", and its first choice: src/testerkit/ui/pages/launch.py, launch_page
Runs (a project with the sequence power_board, the profile line in production, and simulated drivers of its own):
- pytest -v --test-profile line --uut-serial PB-0001: phase 'production', 4 passed
- the same with --rehearse: "Rehearsal of production, saved as development", the same policies, 4 passed; testerkit show prints the line, testerkit runs prints development
- the same with --test-phase development: phase 'development', no policies listed, 4 passed; testerkit show has no rehearsal line
- --rehearse with a changed sequence file, with a calibration date in the past, with --mock-instruments and --auto-confirm: refused each time; --test-phase development with the changed file and with the past date: 4 passed
- --rehearse without a serial number and CI=1: refused, asks for the serial number
- --rehearse with --test-phase development; --rehearse with --sequence power_board; --rehearse with the profile lab: errors
- --rehearse or --test-phase development in PYTEST_ADDOPTS, TESTERKIT_TEST_PHASE=development: refused with profile line
- --test-phase golden with profile line: refused
- unit PB-0002 failed a rehearsal (rail at 3.22 V), then passed in production; PB-0003 failed in production, then passed; PB-0001 passed: testerkit metrics summary shows a first-pass yield of 66.7 %, so PB-0002 counts as passed the first time
- the launch form with profile line: "Run as" offers the three choices; a launch as Rehearsal passed, and the live page and the run's page say "Rehearsal of production, saved as development"
- POST /api/runs with rehearse true and no phase named: ended before a run started
