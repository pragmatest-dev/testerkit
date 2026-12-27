# limits/limits
Checked: 9edc7f8b
Code:
- examples/04-sequence (sequences/rail.yaml, tests/test_rail.py)
- src/testerkit/models/test_config.py
- src/testerkit/models/bounds.py
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/run_scope.py
- src/testerkit/store.py
- src/testerkit/data/measurement_text.py
Decisions: Y22, Y24, Y79, Y124, Y230, Y242
Claims:
- "the same form wherever it is written, and the saved result uses the same words": Y22, Y24; src/testerkit/models/test_config.py, Limit, MeasurementLimitConfig
- "finds the limit by that name": src/testerkit/execution/run_scope.py, _resolve_measurement_limit
- "It converts nothing", 0.06 against 50 mV passes: src/testerkit/models/test_config.py, Limit.__contains__ (issue 88)
- the forms, both ends inside, an open end unchecked: src/testerkit/models/bounds.py, COMPARATOR_CHECKS
- "nominal is only saved" next to low or high: src/testerkit/models/test_config.py, MeasurementLimitConfig.to_limit; Limit.comparator (GELE)
- the error for min and max: src/testerkit/models/test_config.py, _WRONG_LIMIT_KEYS
- "a limit without an end passes every number" in a call: src/testerkit/models/test_config.py, Limit (issue 85); elsewhere nominal alone is EQ and a limit with only a unit is refused: MeasurementLimitConfig.to_limit, _require_some_policy
- NaN: src/testerkit/models/test_config.py, Limit.__contains__
- what a call takes: src/testerkit/models/test_config.py, Limit, extra forbid (issue 159)
- the call under every file, over the marker: src/testerkit/execution/verify.py, _perform_verify (Y289); the rest: configuration/setting-precedence
- no limit, the phase decides: src/testerkit/execution/verify.py, _record_unjudged, _require_limit; the reason: Y124
- refused limits: src/testerkit/models/test_config.py, src/testerkit/models/bounds.py (#86)
- null: src/testerkit/execution/verify.py, _perform_verify (removed); src/testerkit/store.py, merge_definition (issues 213 and 255); a file's null drops the call's limit (get_file_limits), a marker's null does not
- the saved ends of a tolerance or guardband: src/testerkit/execution/sidecar.py, _window_limit, _resolve_single; src/testerkit/data/measurement_text.py, limit_text
Runs (copies of the examples, instruments simulated):
- 3.20, 3.31 and 3.41 V through examples/02-verify: passed, passed, failed with the message on the page
- the first example: 3.31 V [passed], limit 3.2 to 3.4
- profiles/open.yaml over a limit at the top of the sequence: 3.31 [done]; over a limit only on the step: allowed (#255), tests/test_e2e and the validate run below
- low above high, a negative tolerance, both tolerances, guardband 150 in a sequence: testerkit validate, the messages on the page
- {} and {unit: V}: every value passes in a call, an error in a marker, a sequence or a profile
- unit Vv in a profile: refused before the first test
- 0.06 with {high: 50, unit: mV}: passed
- the limit in the file changed after a run: testerkit show prints the old limit
