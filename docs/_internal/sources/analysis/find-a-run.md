# analysis/find-a-run
Checked: f1fa48c8
Code:
- src/testerkit/cli/runs.py
- src/testerkit/data/run_ids.py
- src/testerkit/ui/pages/results/list.py
- src/testerkit/ui/pages/results/detail.py
Decisions: Y234, Y235, Y408, Y424
Claims:
- "the latest 20", filters: cli/runs.py, runs (options)
- the Results fields: ui/pages/results/list.py, results_page; whole value or `*`: data/_sql_helpers.py, whole_or_star_clauses; the hint: analysis/runs_query.py, no_match_hint
- "any start of the ID": data/run_ids.py, resolve_run_id, AmbiguousRunIdError
- --refused: cli/runs.py, runs
Runs (one project, a sequence with a sweep, a retry and simulated instruments):
- runs --outcome, show, show of an errored run, show 3: the output on the page (columns narrowed)
- show during a run: running for the running step, never_ran for those to come (step_status in data/measurement_text.py)
- a run killed with SIGKILL: still RUNNING after three minutes
- runs --refused with nothing refused: No refused runs.
