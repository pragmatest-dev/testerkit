# operator-ui/run-page
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/ui/components/artifact_grid.py
- src/testerkit/ui/components/execution_gantt.py
Decisions: Y150, Y255
Claims:
- tabs, Live, the Show filter: src/testerkit/ui/pages/results/detail.py, result_detail_page, _normalize_show
- Saved opens the step's files or captures: src/testerkit/ui/pages/results/detail.py, show_saved
- Sites: src/testerkit/ui/pages/results/detail.py, _chosen_runs, _render_site_filter
- the unit's newest 100 other runs: src/testerkit/ui/pages/results/detail.py, _load_unit_history, _render_history_tab
- Files from, Captures from: src/testerkit/ui/pages/results/detail.py, _render_saved
- a capture is one sample saved in a channel: src/testerkit/ui/components/artifact_grid.py, captures_by_step
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- every tab of a failed run, a passed run and a launch of two sites; the address after Show, All and Saved; an unknown id
- testerkit steps and testerkit history on a failed run
