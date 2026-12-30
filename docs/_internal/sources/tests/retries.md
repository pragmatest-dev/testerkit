# tests/retries
Checked: d23454b9
Code:
- examples/02-verify/tests/test_rail.py
- examples/02-verify/conftest.py
- pyproject.toml
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/runs.py
- src/testerkit/data/models.py
- src/testerkit/models/project.py
- src/testerkit/models/sequence.py
- src/testerkit/models/test_config.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/reservation.py
- src/testerkit/pytest_plugin/retry.py
Decisions: Y218 (184, 189), Y224
Claims:
- "this one error makes the whole run ... end as errored" (reason): examples/02-verify/tests/test_rail.py, module text ("a single transient failure doesn't kill the run"); run below
- "By default, TesterKit retries nothing", "max_retries", "delay", "when": src/testerkit/models/test_config.py, RetryConfig
- "A sequence ... can hold the same settings, and so can a profile": src/testerkit/models/sequence.py, retry field; src/testerkit/models/project.py, ProfileStep
- "Without it, both are retried", "also retries a reading outside its limit": Y224; src/testerkit/pytest_plugin/retry.py, apply_when
- "one of its fixtures broke, or verify got no value" is errored: src/testerkit/pytest_plugin/retry.py, judge_report; runs below
- "An attempt with a failed reading and then an error in the test counts as errored": src/testerkit/data/models.py, escalate_outcome; src/testerkit/pytest_plugin/retry.py, note_verdict
- "So does a unit whose first run errored, also before its first reading": src/testerkit/analysis/measurements_query.py, _ATTEMPT, _RUN_CTES
- "Each attempt is saved as a step": src/testerkit/pytest_plugin/hooks.py, _start_item_step
- "The last attempt decides": src/testerkit/data/models.py, final_attempts, retry_aware_rollup
- "Only the vector that went wrong is retried": run below
- "or the whole loop when the test loops over the vectors itself": tests/sweeps, runs in its sources file
- "wait until its last attempt has ended", "delay included": src/testerkit/pytest_plugin/hooks.py, _reserve_step, _end_step_hold, pytest_runtest_logfinish; Y218 (184, 189); run below
- "A retry prepares a fixture again if it is made for each test": run below
- "One that several tests share is prepared again only if it broke": pytest-rerunfailures 16.7, _remove_cached_results_from_failed_fixtures (read, not run)
- "psu is shared": examples/02-verify/conftest.py, psu (session scope)
- "the share of units whose first run passed": src/testerkit/analysis/measurements_query.py, _yield_sql (results; attempts, with or without readings)
Runs (copy of examples/02-verify unless named):
- pytest -v tests/test_rail.py::test_intermittent_glitch, then testerkit show <run id>: RERUN, PASSED, the output under "Recorded attempts"
- the same without the marker: errored test and errored run
- the same with when="errored" and the simulated multimeter at 3.12 V: one retry, then failed; the output under "Failed or errored"
- the same without when, multimeter at 3.12 V: three attempts, errored, failed, failed; run failed
- a missed limit and a false assert, then good: retried without when and with when="failed"; a missed limit with when="errored" and an error with when="failed": not retried
- verify with None, and a false assert in a fixture, with when="errored": errored and retried
- measure with a low value and with None: done, not retried
- an error after a measure: the first attempt keeps its reading
- a missed limit, then a pass: both readings in show, run passed
- an error at the second of three swept values: only that value runs again
- a fixture made for each test runs twice for two attempts, a module fixture once
- a copy of examples/12-parallel-sites with delay=2 and an error in the first attempt: the second site's first attempt starts only after the first site's second one has ended
- testerkit metrics summary and testerkit metrics retest: a unit passed on a retry counts in FPY and not as retested; a unit that failed, then passed in a second run counts as retested and not in FPY
