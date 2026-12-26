# analysis/yield
Checked: f1fa48c8
Code:
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/metrics.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: none recorded for the formulas on main
Claims:
- first and last run, per part, unit, phase and sequence: _YIELD_SQL, first_runs, last_runs
- rolled throughput yield, a step that never passed left out: _YIELD_SQL, step_agg, step_rty
- trend: _TREND_SQL
- one group on the screen: metrics_page.py, _fetch_yield_data; measurements_query.py, yield_overall
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards: summary and trend, compared with the hand calculation
- one unit on two stations: FPY N/A, and 100% with only the second station
- one unit in two sequences, one failed: FPY and Final 100%
- a retry inside a run: RTY 50%, FPY 100%
- passed, then stopped with Ctrl-C: Final 0%
