# operator-ui/results
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/results/list.py
- src/testerkit/ui/shared/components.py
Decisions: Y143
Claims:
- the Configuration tab lists --mock-instruments under Command line: src/testerkit/ui/pages/results/configuration.py, _command_panel; src/testerkit/pytest_plugin/run_config.py, _OVERRIDE_FLAGS
- columns and counts: src/testerkit/ui/pages/results/list.py, _build_table, _render_stats
- no filters: src/testerkit/ui/pages/results/list.py, results_page
- the headings sort all runs, Steps has no arrow: src/testerkit/ui/pages/results/list.py, _SORT_KEYS; src/testerkit/analysis/runs_query.py, RUN_SORTS; src/testerkit/ui/shared/components.py, data_table
- Pass Rate (page) counts attempts: src/testerkit/ui/pages/results/list.py, _render_stats
- the refused runs: src/testerkit/ui/pages/results/list.py, _render_notice, _try_again
- filters of the command: testerkit runs --help
- Latest: src/testerkit/ui/pages/results/list.py, _render_stats
- no screen names simulated instruments: grep of src/testerkit/ui/pages for "mock" finds only the launch form; the policies refuse mocks outside development (docs/profiles/policies.md)
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- the list with data and with none; a run started while it was open appeared; headings clicked: tests/test_ui/test_list_sorting.py
- a run with --mock-instruments: no word about it on /, /results, the run page, /metrics, /explore, /uuts; run_config.json lists the option
