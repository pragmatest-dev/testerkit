# analysis/yield
Checked: f1fa48c8
Code:
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/metrics.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: none recorded for the formulas on main, Y408
Claims:
- attempts (passed, failed, errored; with or without readings), a unit's first attempt and whether any attempt passed, per part, unit, phase and sequence: _RUN_CTES, _yield_sql, results, first_tried
- the development rule follows the runs: other_phase_runs_in_view
- checked in tests/test_measurements_query/test_yield_rule.py
- rolled throughput yield, a step that never passed left out: _YIELD_SQL, step_agg, step_rty
- trend: _TREND_SQL
- one group on the screen: metrics_page.py, _fetch_yield_data; measurements_query.py, yield_overall, yield_by_sequence
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards: summary and trend, compared with the hand calculation
- a retry inside a run: RTY 50%, FPY 100%
