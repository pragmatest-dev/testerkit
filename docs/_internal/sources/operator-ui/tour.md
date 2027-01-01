# operator-ui/tour
Checked: f1fa48c8
Code:
- src/testerkit/ui/shared/layout.py
- src/testerkit/ui/custom.py
- src/testerkit/ui/shared/theme.py
Decisions: Y208, Y258, Y406
Claims:
- sidebar groups and names, the running tests, the bell: src/testerkit/ui/shared/layout.py, create_sidebar, _create_running_tests, _create_prompts_bell
- the light and dark switch, Device / Light / Dark, Light without a choice, kept in the browser: src/testerkit/ui/shared/theme.py, theme_switch; tests/test_ui/test_theme_switch.py
- reports stay light: src/testerkit/data/outcome_colors.py and reports/templates use the light values only
- the experimental mark: src/testerkit/ui/shared/layout.py, _nav_item
- the project's own pages: src/testerkit/ui/custom.py, load_project_pages
- Configured, Observed, Error: src/testerkit/ui/shared/services.py, stations_with_provenance; src/testerkit/ui/shared/components.py, problem_table_rows
- Ctrl+C stops the runs of the server: src/testerkit/api/serve_stop.py
- a dark page prints light: src/testerkit/ui/shared/theme.py, _CHOSEN (beforeprint, afterprint)
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- testerkit serve: the two printed lines (port changed to 8766; 8000 is the default in the command)
- Ctrl+C on the server with two runs waiting: it waited for their cleanup, both ended as terminated
