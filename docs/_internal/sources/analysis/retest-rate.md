# analysis/retest-rate
Checked: f1fa48c8
Code:
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/metrics.py
Decisions: none recorded for the formulas on main, Y408
Claims:
- units, runs, grouping without the sequence: _RETEST_SQL, retest
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards: 20.0%, 0.2
- one unit in two sequences: 100%; two runs without a serial number: 2 units, 0%; a retry: 0%; one unit on two stations: two rows, 0%
- a retest on the next day: 0% by day, counted with --period week
