# profiles/phases
Checked: 1f2d21bd
Code:
- src/testerkit/models/project.py
- src/testerkit/execution/phase_policy.py
- src/testerkit/execution/identity.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/data/schemas.py
- src/testerkit/data/_sql_helpers.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/analysis/steps_query.py
- src/testerkit/cli/metrics.py
- src/testerkit/api/app.py
- src/testerkit/mcp/tools.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: Y35, Y185, Y205, Y223, Y260
Claims:
- "Only development is built in": src/testerkit/models/project.py, DEVELOPMENT; src/testerkit/execution/phase_policy.py, check_phase_name
- "saves the phase with each run": src/testerkit/data/schemas.py, column test_phase
- "filter yield and most other metrics by phase": src/testerkit/cli/metrics.py, _base_filters; src/testerkit/api/app.py, the /metrics routes; src/testerkit/mcp/tools.py, metrics_tool. The exception is asset utilization: src/testerkit/ui/pages/metrics_page.py, _compute_instrument_utilization
- "they leave development out as soon as the data you're looking at includes measurements from another phase": src/testerkit/analysis/measurements_query.py, other_phase_in_view and MeasurementsQuery._effective_phase; src/testerkit/data/_sql_helpers.py, phase_clauses, used by the part and step Pareto in runs_query.py and steps_query.py; src/testerkit/ui/pages/metrics_page.py, _phase_query_arg
- "Results within a phase can only be compared if its runs met the same conditions": the reason recorded in Y223
- "TesterKit asks for it, and doesn't start the run until it has one": src/testerkit/execution/identity.py, resolve_serial (an empty answer stops the run); src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial
- "starts with the default policies on", "a serial number", "a limit for each reading a test checks": src/testerkit/models/project.py, DEFAULT_ON, PhasePolicy.setting
- "the place for a test solution that isn't finished", "nothing is required": the owner's reason, given 2026-12-26: its own default policies allow a quick start while pieces are missing, and fast iteration
- "It starts with no policies": src/testerkit/models/project.py, PhasePolicy.setting
- "the only phase in which TesterKit lets you simulate instruments": src/testerkit/pytest_plugin/phase_check.py, check_launch, _mock_problems
- "If you name one phase and the profile another, the run doesn't start", "The exception is development": src/testerkit/pytest_plugin/helpers.py, requested_test_phase
- "Every phase except development has to be set up in the project": src/testerkit/execution/phase_policy.py, check_phase_name
- "saved in another phase only when you or the profile asked for that phase": src/testerkit/pytest_plugin/helpers.py, _decide_phase_rules
Runs (a project with a sequence, the profiles lab in development and line in production, and simulated drivers of its own):
- pytest -v --sequence power_board: phase 'development', 4 passed, saved as development
- pytest -v --test-profile line --uut-serial PB-0001: phase 'production', 4 passed, saved as production
- pytest -v --sequence power_board --test-phase validation (not under phases:): "unknown phase 'validation'", no run saved
- pytest -v --test-profile line --test-phase golden: "conflicts with profile 'line'", no run saved
- pytest -v --test-profile line --test-phase development, no serial number: 4 passed, saved as development
- the same with TESTERKIT_TEST_PHASE=development instead of the option: refused, conflicts with the profile
- pytest -v --test-profile line without a serial number: asks for it and waits, no run saved
- --mock-instruments with profile line: refused before the first step; without a profile: the run starts, in development
- testerkit metrics summary, trend, retest, time-loss, ppk and pareto --group-by step or measurement with runs of both phases: production only; with --test-phase all: both
- testerkit metrics summary --profile-id lab, where every run is development: the development run is shown
- GET /api/metrics/summary, trend, retest and time-loss: production only; with test_phase=all: both
- MeasurementsQuery.yield_overall, which the Metrics screen reads: production only; with phase="all": both
