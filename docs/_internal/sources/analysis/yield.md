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
- one run done (only measure, with a limit) and one passed: FPY and Final 50% (dev at 451b20fd)
- one unit on two stations: FPY N/A, and 100% with only the second station
- one unit in two sequences, one failed: FPY and Final 100%
- a retry inside a run: RTY 50%, FPY 100%
- passed, then stopped with Ctrl-C: Final 0%
- one unit failed in validation and passed in production: a row each in summary; MeasurementsQuery.yield_overall (the Yield tab) with both phases: FPY 100%
- two parts with the same serial number: yield_overall counts one unit (COUNT DISTINCT unit, _YIELD_OVERALL_SQL)
- failed on one station day, passed on the next: FPY and Final of the first day count it as not passed
