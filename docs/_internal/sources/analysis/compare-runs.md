# analysis/compare-runs
Checked: f1fa48c8
Code:
- src/testerkit/cli/runs.py
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/cli/reads.py
Decisions: none
Claims:
- no command compares runs: testerkit --help
- whole ID for files: run with a short ID finds nothing
- later attempts replace: the script on the page
- content_hash: execution/run_config.py, content_hash
Runs (one project, a sequence with a sweep, a retry and simulated instruments):
- export and compare_runs.py on both pairs: the output on the page
- run_config.json of both runs: the hashes on the page
- the second pair recorded again: the command and output on the page
