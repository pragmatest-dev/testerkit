# limits/derive-limits
Checked: 9edc7f8b
Code:
- examples/05-part-spec
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/execution/connections.py
Decisions: none
Claims:
- one file in parts/ is used, else --uut-part-number: src/testerkit/pytest_plugin/helpers.py
- nominal without tolerance and accuracy is not judged: limits/spec-limits
- a misspelled characteristic: src/testerkit/execution/connections.py, resolve_test_connections; testerkit validate reports OK
- several parts and none chosen: an error before the run in development, a question first in other phases: src/testerkit/pytest_plugin/helpers.py, _choose_part, identity_prompts_allowed
- a step without limits uses the marker: configuration/setting-precedence
Runs (copy of example 05, instruments simulated):
- the sequence: limit 3.234 to 3.366; value 3.35: 3.283 to 3.417
- characteristic rail_33: validate OK, step errored with the message on the page
- the page's test and sequence with powered_psu, the marker with and without the sequence: limit 3.234 to 3.366
- two part files, no --uut-part-number: the run doesn't start; with DEMO-BUCK-3V3: it runs
