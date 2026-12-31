# runs/outcomes
Checked: 9ca1bf40
Code:
- src/testerkit/pytest_plugin/helper_asserts.py
- src/testerkit/data/models.py
- src/testerkit/data/backends/_event_accumulator.py
- src/testerkit/data/backends/_row_helpers.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/verify.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/sequence_cleanup.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/cli/runs.py
- src/testerkit/ui/shared/components.py
- examples/02-verify/conftest.py
- examples/04-sequence/sequences/rail.yaml
Decisions: Y193, Y218 (190), Y225, Y232, Y238, Y75, Y218 (4), Y218 (75)
Claims:
- "a failed reading is a result", "the state of the bench is unknown": docs/_internal/decisions/sequences.md, Y193 (its recorded reason)
- the outcomes and their order: src/testerkit/data/models.py, Outcome, _OUTCOME_SEVERITY, escalate_outcome
- what makes a step passed, failed or done: src/testerkit/pytest_plugin/hooks.py, _stamp_step_from_call_outcome, mark_step_judgment_intent, pytest_assertion_pass
- measure doesn't check its low or high limit, the reading and the step done: the same functions; src/testerkit/execution/run_scope.py, mark_judged; the run below
- verify and measure are fixtures from TesterKit: src/testerkit/pytest_plugin/__init__.py, verify, measure
- a test's own pytest.fail(), pytest.raises/warns/deprecated_call/RaisesGroup with nothing or the wrong one and a unittest unexpected success are failed; pytest-timeout, pytest's usage complaints and a fixture's pytest.fail() are errored: src/testerkit/execution/verify.py, is_failed_check, _PYTEST_CHECKS (Y388, Y396)
- which passing asserts count: src/testerkit/pytest_plugin/helper_asserts.py, assert_counts, tests_folders (Y390)
- when a run is terminated: src/testerkit/pytest_plugin/hooks.py, _stamp_step_from_exception, _record_interrupt; src/testerkit/pytest_plugin/sequence_cleanup.py, request_stop; src/testerkit/pytest_plugin/run_instruments.py, connect_role
- a run whose steps were all skipped is saved as skipped: src/testerkit/data/models.py, retry_aware_rollup; pytest's skip marker on every test leaves no run: Y218 (75) (established by the lead, not run again)
- an expected failure is passed, its reading stays failed: src/testerkit/pytest_plugin/hooks.py, _expected_failure, _stamp_step_from_report; Y232
- an empty reading is errored: src/testerkit/execution/verify.py, _compute_outcome
- a cleanup that raises makes a passed or done step errored, a failed one stays failed, the run is errored: src/testerkit/execution/run_scope.py, amend_ended_step, finalize; src/testerkit/pytest_plugin/hooks.py, the report hook that calls amend_ended_step
- after a failed step the next one starts, except after a failed setup step; after an error a sequence goes to its cleanup steps: Y193, Y218 (190); src/testerkit/pytest_plugin/sequence_cleanup.py, SequenceCleanup.setup_reason
- "cleanup was attempted", "without its full cleanup": Y238; src/testerkit/data/models.py, Outcome; src/testerkit/pytest_plugin/hooks.py, pytest_keyboard_interrupt, _abort_session; src/testerkit/pytest_plugin/sequence_cleanup.py, _ended_early
- the run's outcome, last attempt of each step: src/testerkit/execution/run_scope.py, RunScope.finalize; src/testerkit/data/models.py, retry_aware_rollup, final_attempts
- a crash of pytest is errored: src/testerkit/pytest_plugin/hooks.py, pytest_internalerror; Y225 (established by the lead, not run again)
- an instrument looked up by name that can't be connected: Y218 (4) (run for runs/run-lifecycle, not run again)
- "never_ran", "Never Ran": src/testerkit/cli/runs.py, show; src/testerkit/ui/shared/components.py, display_status
- steps left out of a sequence are skipped: src/testerkit/data/backends/_row_helpers.py, _append_not_started, and the run below
Runs (copies of examples/02-verify and 04-sequence, each with its own data folder):
- a test file with the seven tests on the page, pytest --uut-serial=SN001, SIGINT during test_burn_in, testerkit show: the output on the page (lines Station, Phase, Started, Ended, Steps and Measurements left out)
- the same, the process killed during test_burn_in: run aborted, test_burn_in aborted, test_final_voltage never_ran
- the same with -x: run failed, later steps never_ran
- only test_input_voltage and the skipped test: run done
- -k input_voltage: run done, the tests left out never_ran
- a retried test that fails, then passes: both attempts shown, run passed with other steps never_ran
- measure with a limit, value inside and outside: reading done, step done, run done; with a verify or an assert beside it the step is passed (dev at 451b20fd)
- xfail on a missed limit: reading failed, step passed, run passed
- verify with None: reading and step errored
- a fixture that raises after its test passed: step errored
- three input voltages, one outside the limit: step failed
- 04-sequence with -k rail_within_spec: the other steps skipped, run passed
- https://docs.pytest.org/en/stable/how-to/skipping.html: the anchor exists
