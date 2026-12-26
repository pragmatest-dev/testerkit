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
- a unit that failed yesterday and passed today: FPY 100% with --since today, and in the row of its first day with an earlier --since
- one running run and one run without a reading: summary and pareto both say 2
- testerkit runs --since with a date: local midnight, with --utc midnight UTC (cli/_time.py, resolve_since_until)
