# analysis/process-capability
Checked: f1fa48c8
Code:
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/metrics.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: none recorded for the formulas on main, Y408
Claims:
- formula, grouping, minimum, order: _PPK_ROWS_SQL, ppk; a row per step and input set (Y248): _PPK_MEASURED
- one reading of each unit, first or last over its history, or all (Y247): _PPK_UNIT_READINGS_SQL, _PPK_PICKED_SQL
- checked by hand in tests/test_measurements_query/test_ppk_rows.py
- colors and 15 rows: metrics_page.py, _render_ppk_table
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards: ppk and ppk --json; mean, sigma, Ppk and Pp calculated separately from the twelve readings
- NIST handbook 6.1.6: "about 50 independent data values" (read 2026-12-25)
- a failed measurement with 4 readings: not in the table
