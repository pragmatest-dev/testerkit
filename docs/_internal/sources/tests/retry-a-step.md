# tests/retry-a-step
Checked: 9edc7f8b
Code:
- examples/02-verify/tests/test_rail.py
- src/testerkit/models/test_config.py
- src/testerkit/pytest_plugin/retry.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/markers.py
- src/testerkit/execution/profile_steps.py
Decisions: Y224
Claims:
- "Retry settings": src/testerkit/models/test_config.py, RetryConfig
- "testerkit_retry(2) is refused": src/testerkit/pytest_plugin/hooks.py, _translate_retry_markers; run below
- "The profile's retry replaces the step's, and the step's replaces the marker's", "Each replaces the whole setting": src/testerkit/execution/profile_steps.py, override_step; src/testerkit/pytest_plugin/markers.py, apply_entry_markers; runs below
- "In code, a marker on the test replaces one on its class": src/testerkit/pytest_plugin/markers.py, field_markers; run below
- "A run that you stop is not retried": runs below
- "An attempt starts with the instruments as the last one left them": tests/retries, sources
Runs:
- copy of examples/02-verify: the marker, --sequence rail_check and --test-profile old_meter: RERUN, PASSED, both attempts in show
- a test that always breaks, marker with 2: three attempts, all errored in show; step with 1: two; step with 0: one; step without retry: three; profile with 3 over the step: four; profile with 0: one; profile without a sequence, 3: four
- a marker with when="errored" and a false assert: one attempt; under a step with only max_retries: 1: two
- class marker 1: two attempts; 3 on the test: four; 0 on the test: one
- a misspelled name with 2: three attempts
- on_fail: stop and a second attempt that passes: the next step runs; an errored step: three attempts, then the run stops
- timeout_seconds: 1 on a slow step with 2: three attempts
- Ctrl-C (SIGINT) in a test with 2, and PromptCancelledError raised in a test with 1: one attempt
- the test of the page with powered_psu, with the marker, --sequence rail_check and --test-profile old_meter: one rerun, passed
