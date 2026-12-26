# analysis/process-capability
Checked: f1fa48c8
Code:
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/metrics.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: none recorded for the formulas on main
Claims:
- formula, grouping, minimum, order: _PPK_SQL, ppk
- colors and 15 rows: metrics_page.py, _render_ppk_table
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards: ppk and ppk --json; mean, sigma, Ppk and Pp calculated separately from the twelve readings- a sweep of five loads: one row with all readings
- NIST handbook 6.1.6: "about 50 independent data values" (read 2026-12-25)
- a failed measurement with 4 readings: not in the table
