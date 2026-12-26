# analysis/check-line-health
Checked: f1fa48c8
Code:
- src/testerkit/cli/metrics.py
- src/testerkit/cli/runs.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: see analysis/metrics
Claims:
- the claims of the pages it links to
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- every command on the page, on the ten boards; the Metrics screen on the same data shows the same numbers
