# tests/measurements
Checked: 7ae39de0
Code:
- examples/02-verify/tests/test_rail.py
- examples/02-verify/conftest.py
- examples/02-verify/README.md
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/run_scope.py
- src/testerkit/models/test_config.py
- src/testerkit/models/bounds.py
- src/testerkit/models/project.py
- src/testerkit/data/schemas.py
- src/testerkit/data/read_models.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/cli/runs.py
Decisions: Y124, Y223, Y242
Claims:
- "saves the value and fails the test if it is outside the limit": examples/02-verify/README.md, Why this shape; "isn't saved as a measurement": run of examples/01-vanilla, see tests/tests
- "The tests here leave the supply on": examples/02-verify/conftest.py, psu (no teardown)
- "the test stops at that line", "by default a reading outside the limit fails the test only after the remaining conditions have run": src/testerkit/execution/verify.py, _perform_verify (LimitFailure raised, or collected in a loop over vectors)
- "No limit found: the phase decides", "Each phase has a setting": src/testerkit/execution/verify.py, _record_unjudged, _require_limit; src/testerkit/models/project.py, DEFAULT_ON, PhasePolicy (the setting verify_limit_configured, for development too); reason in Y124
- "measure compares nothing, even with a limit from the call or a sequence", "the test as passed if nothing else in it fails": src/testerkit/execution/verify.py, _perform_measure; src/testerkit/execution/run_scope.py, log_measurement (mark_judged for a low or high end); issue 112
- "Saved fields": src/testerkit/data/schemas.py, _MEASUREMENT_STRUCT; src/testerkit/execution/run_scope.py, RunScope.measure, _auto_traceability
- "errored for an empty reading in verify or a limit that can't be worked out": src/testerkit/execution/verify.py, _compute_outcome; src/testerkit/execution/run_scope.py, RunScope.measure (a limit that cannot be resolved)
- "A sequence lists limits by measurement name", "no longer finds a limit listed under the old name", "A limit in the call still applies": src/testerkit/execution/run_scope.py, _resolve_measurement_limit
- "groups results by name": src/testerkit/analysis/measurements_query.py, pareto, ppk; src/testerkit/data/read_models.py, MeasurementIdentity
- "A test can save a name once", "once for each set of conditions", "In a plain for loop": src/testerkit/execution/run_scope.py, _guard_duplicate (the key has the name, the connection and the vector)
- "None", "NaN": src/testerkit/execution/verify.py, EmptyReading, _perform_verify; src/testerkit/models/test_config.py, Limit.__contains__; Y242
- "9.91E37 ... passes a limit with only a low end": src/testerkit/models/bounds.py, COMPARATOR_CHECKS; issue 97
Runs:
- pytest tests/test_rail.py::test_rail_within_spec (copy of examples/02-verify), then testerkit show <run id>: the first output, lines left out
- the same with the simulated multimeter at 3.12 V: the failed output and pytest's LimitFailure line
- pytest tests/test_current.py, then testerkit show <run id>: input_current done, test done
- verify without a limit: done with a warning in development; errored and not saved in a phase validation with its default for the limit check
- verify outside its limit followed by measure: failed, the measure did not run; in a loop over vectors both readings saved, then failed
- measure with a limit and 9.9 V: measurement done, test passed
- the same name twice in one test: errored, only the first saved; in a sweep: saved for each value
- verify with None: errored, saved empty; with NaN: failed; with 9.91e37 against a low end: passed, against a low and high end: failed; measure with None and NaN: done
- a limit marker for v_rail and a verify named rail_3v3: done with a warning; with the limit in the call: judged
- a plain for loop with one name: errored at the second reading, only the first saved
- a sweep over the vectors fixture and one over an argument, first value outside: both values saved, test failed
- verify_limit_configured on for development and off for validation: the two results without a limit changed places
