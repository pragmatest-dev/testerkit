# limits/limit-functions
Checked: 9edc7f8b
Code:
- src/testerkit/execution/limits.py
- src/testerkit/execution/sidecar.py
- src/testerkit/models/test_config.py
- src/testerkit/execution/harness.py
Decisions: none recorded for callable; Y81 (formulas wait)
Claims:
- a dotted name is imported and called with the context: src/testerkit/execution/limits.py, evaluate_callable_limit
- get_param returns None for an unknown name: src/testerkit/execution/harness.py, Context.get_param
- low, high or nominal win, unit and comparator beside callable are ignored, guardband is applied: src/testerkit/execution/sidecar.py, _resolve_single
- None is no limit: src/testerkit/execution/sidecar.py, _resolve_single; src/testerkit/execution/verify.py, _record_unjudged
- callable as Python text, conditions by name and ctx: src/testerkit/execution/limits.py, evaluate_callable_limit
- text is refused in a launch request: src/testerkit/execution/inline.py, check_inline_limits
Runs (the example project of limits/vary-a-limit, instruments simulated):
- the files on the page: the output on the page; the same from a marker, a profile, the top of a sequence, and in a band
- high 0.01 or nominal beside callable: that value judges; unit V and comparator LT: ignored
- low 0 in the function, guardband_pct 10: 0.002 to 0.038
- a function that returns None: done, with a warning
- riple_limit: validate OK, the step errored without a measurement, the message on the page
- a value set with context.configure before verify: get_param returns it
- the text on the page: limits 0.04 and 0.07
- a value saved with observe before verify: get_observation returns it in the function, get_param does not; the limit follows it
- ripple_limit in a step without temperature: TypeError, the step errored without a measurement
- check_inline_limits with text: ConfigError
