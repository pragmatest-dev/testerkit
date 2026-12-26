# analysis/defect-rates
Checked: f1fa48c8
Code:
- src/testerkit/analysis/measurements_query.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: none recorded for the formulas on main
Claims:
- DPMO over all readings: _YIELD_SQL, meas_agg, meas_dpmo
- DPPM over runs, failed and errored: _YIELD_SQL, run_dppm
- Total Failures without errored: metrics_page.py, _fetch_yield_data
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards: 58824 and 250000, by hand and by summary
- a retried step: DPMO 500000 with one failed attempt of two
