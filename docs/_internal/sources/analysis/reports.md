# analysis/reports
Checked: d3a8a21b
Code:
- src/testerkit/cli/runs.py
- src/testerkit/reports/core.py
- src/testerkit/reports/templates/default.html
Decisions: none; no recorded reason
Claims:
- "Without -o, the report goes to the current folder": cli/runs.py, show; reports/core.py
- what the report shows (units, conditions, retry, "(not judged)", "not connected"): reports/templates/default.html; reports/core.py, _conditions_filter, _filter_fmt_limit, _load_step_notes
- colours of the outcomes, the same as the run page: data/outcome_colors.py
- "-t works for HTML and PDF": cli/runs.py, show
- "default.html replaces the built-in one": reports/core.py, template lookup
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- show -f html, pdf, csv, json; -t certificate; -t nope: the output on the page
