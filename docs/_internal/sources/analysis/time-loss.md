# analysis/time-loss
Checked: f1fa48c8
Code:
- src/testerkit/analysis/measurements_query.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: none recorded for the formulas on main, Y408
Claims:
- sums by outcome, ended runs only: _TIME_LOSS_SQL
- average, extremes, 95th percentile: _YIELD_SQL, _YIELD_OVERALL_SQL
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards: the run times from testerkit runs --json, added by hand, and time-loss
- a run still going: No data found; a stopped run: in the total only
- a run with measure only: outcome done
