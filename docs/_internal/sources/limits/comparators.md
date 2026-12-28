# limits/comparators
Checked: 9edc7f8b
Code:
- src/testerkit/models/test_config.py
- src/testerkit/models/bounds.py
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/verify.py
- src/testerkit/data/measurement_text.py
- src/testerkit/prompts/core.py
Decisions: Y22, Y164, Y242
Claims:
- the table: src/testerkit/models/bounds.py, COMPARATOR_CHECKS
- the names in capitals: src/testerkit/models/enums.py, Comparator
- the default, GELE or EQ: src/testerkit/models/test_config.py, Limit.comparator, MeasurementLimitConfig.to_limit; a number as nominal alone states its comparator: _check_entry_judges, execution/limits.py check_limit_can_judge
- NaN also fails NE: src/testerkit/models/test_config.py, Limit.__contains__
- 9.91E37 passes a limit with only low: issue 97 (Y287)
- the wrong end is an error: src/testerkit/models/bounds.py, check_bound_sides
- a one-sided comparator with a tolerance or the part: Y164; src/testerkit/execution/sidecar.py, _window_limit; src/testerkit/execution/limits.py, _calculate_bounds
- EQ is exact, ignores low and high, and fails without nominal: src/testerkit/models/bounds.py, COMPARATOR_CHECKS (issue 85)
- verify refuses text: src/testerkit/execution/verify.py, _perform_verify
- text in the limit of a prompt: src/testerkit/models/test_config.py, _check_text_nominal, PromptConfig._check_limit; src/testerkit/prompts/core.py, record_answer
Runs (copies of the examples, instruments simulated):
- every comparator at and beside its ends, as a call and as a file entry: as in the table
- i_in 0.3 A with LT, 0.042 A with only high, hw_code 3 with EQ, fw_version as text: the output on the page
- LE with low, GE with high, le and <=: errors
- 0.1 + 0.2 against EQ 0.3: fails
- sequences/ask.yaml with the stand-in answers red (failed, the message on the page) and green (passed), under --auto-confirm; the page leaves out auto_answer
- {low: 0, high: 5, comparator: LE}: the message on the page
