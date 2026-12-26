# data/refused-runs
Checked: 9edc7f8b
Code:
- src/testerkit/data/_run_refusals.py
- src/testerkit/data/refused_runs.py
- src/testerkit/data/_runs_duckdb_daemon.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/cli/runs.py
- src/testerkit/ui/pages/results/list.py
- src/testerkit/mcp/tools.py
Decisions: Y157, Y218 (158) to (165), (167), (168)
Claims:
- the notice: src/testerkit/analysis/runs_query.py, RefusedRunFiles.notice_lines
- the reasons: src/testerkit/analysis/runs_query.py, _REASON_LABELS; src/testerkit/data/_run_refusals.py, classify_failure
- "about a minute", "for at least a week": src/testerkit/data/_run_refusals.py, IN_MOMENT_GAPS, next_auto_retry; src/testerkit/data/_runs_duckdb_daemon.py, _retry_not_added_runs
- "doesn't change or delete": src/testerkit/data/refused_runs.py, try_adding_refused_runs_again
Runs:
- a data directory with a file of format 0.1, one of format 0.3, a cut file, a file without read permission and a second copy of a run: the notice, runs --refused, the Results page with Show runs
- permission given back, the cut file deleted, runs add-again: the output on the page- the file of format 0.3 replaced by a readable one, runs add-again: now listed
