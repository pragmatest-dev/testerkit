# data/refused-runs
Checked: d23454b9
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
- not saved, tried again from the events (#343, Y342): src/testerkit/data/_runs_duckdb_daemon.py, RunSaver; src/testerkit/data/_duckdb_daemon.py, _reopen_unsaved_runs, _maintain_open_runs, _catch_up
- not shown while tried again: src/testerkit/data/_accumulator_pool.py, hide; still reading, waiting, unreadable events: _runs_duckdb_daemon.py, RunSaver.save, _save_from_index, _unreadable
- pytest doesn't wait: src/testerkit/pytest_plugin/hooks.py
Runs:
- a data directory with a file of format 0.1, one of format 0.3, a cut file, a file without read permission and a second copy of a run: the notice, runs --refused, the Results page with Show runs
- permission given back, the cut file deleted, runs add-again: the output on the page- the file of format 0.3 replaced by a readable one, runs add-again: now listed
- a test that observes 2**64: the notice, runs --refused, add-again, restart, and saved once by a version that can write it
