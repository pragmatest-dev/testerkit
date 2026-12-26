# analysis/flaky-tests
Checked: f1fa48c8
Code:
- src/testerkit/analysis/steps_query.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/cli/runs.py
Decisions: none
Claims:
- order of attempts: analysis/steps_query.py, list_for_run
- last attempt decides: execution/run_scope.py, finalize
- no conditions in the list: a retried sweep has one step row for each attempt
Runs (one project, a sequence with a sweep, a retry and simulated instruments):
- flaky_tests.py and show: the output on the page
