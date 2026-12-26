# analysis/reports
Checked: d3a8a21b
Code:
- src/testerkit/cli/runs.py
- src/testerkit/reports/core.py
- src/testerkit/reports/templates/default.html
Decisions: none; no recorded reason
Claims:
- "Without -o, the report goes to the current folder": cli/runs.py, show; reports/core.py
- "The Units column is empty", no colour: reports/templates/default.html reads `units`, the key is `unit`
- "-t works for HTML and PDF": cli/runs.py, show
- "default.html replaces the built-in one": reports/core.py, template lookup
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- show -f html, pdf, csv, json; -t certificate; -t nope: the output on the page
