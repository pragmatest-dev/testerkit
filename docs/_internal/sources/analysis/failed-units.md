# analysis/failed-units
Checked: f1fa48c8
Code:
- src/testerkit/cli/runs.py
- src/testerkit/cli/reads.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/ui/shared/services.py
Decisions: Counting rules of 2026-12-22 (an error or a stop never erases a failure): not built; the page says what the code does
Claims:
- a unit that passed any attempt counts in final yield: measurements_query.py, _yield_sql, ever_passed
- the UUTs screen counts passed and failed runs: ui/shared/services.py, uuts_from_runs
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- show, history and runs for SN004; UUT History on its run page; the UUTs screen
- the retest, with a lot number that the page leaves out
