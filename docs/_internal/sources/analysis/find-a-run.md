# analysis/find-a-run
Checked: f1fa48c8
Code:
- src/testerkit/cli/runs.py
- src/testerkit/data/run_ids.py
- src/testerkit/ui/pages/results/list.py
- src/testerkit/ui/pages/results/detail.py
Decisions: Y234, Y235
Claims:
- "the latest 20", filters: cli/runs.py, runs (options)
- "no search field": ui/pages/results/list.py, results page
- "any start of the ID": data/run_ids.py, resolve_run_id, AmbiguousRunIdError
- "counts every step that didn't fail": ui/pages/results/detail.py, _render_overview_tab
- --refused: cli/runs.py, runs
Runs (one project, a sequence with a sweep, a retry and simulated instruments):
- runs --outcome, show, show of an errored run, show 3: the output on the page (columns narrowed)
- show during a run: never_ran for the running step
- a run killed with SIGKILL: still RUNNING after three minutes
- runs --refused with nothing refused: No refused runs.
