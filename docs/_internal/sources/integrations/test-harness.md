# integrations/test-harness
Checked: d3a8a21b
Code:
- src/testerkit/execution/harness.py
- src/testerkit/execution/run_scope.py
- src/testerkit/data/backends/parquet.py
- src/testerkit/data/run_store.py
Decisions: none recorded
Claims:
- vectors, product: execution/harness.py, TestHarness.__init__
- an error does not stop the loop, retry: execution/harness.py, TestHarness.run_with_retry
- return and yield: execution/harness.py, TestHarness._record_result
- limit by name: execution/harness.py, TestHarness._resolve_limit
- aborted: execution/run_scope.py, RunScope.record_external_outcome, finalize
- not listed until told: data/run_store.py, announce_run_file
Runs (one project, simulated instruments):
- the script as shown, and show: the output on the page
- an error in one vector: errored, the next vector ran
- Ctrl-C in the second vector: passed without the except block, aborted with it
- a retry; expand: product; yield; verify from testerkit in the function: unjudged, with a warning
- saved without announce_run_file while the service ran: not listed after 20 s
