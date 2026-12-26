# sequences/reuse-a-sequence
Checked: c6194c1e
Code:
- src/testerkit/execution/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/cli/validate.py
Decisions: Y21, Y54, Y161, Y12
Claims:
- "of the same kind as the default": src/testerkit/execution/sequence.py, check_interface_value
- "repeats the whole called sequence, once for each value": src/testerkit/pytest_plugin/hooks.py, _plan_call
- "If a name is in both, the sweep applies": src/testerkit/execution/sequence.py, resolve_names
- "Swept values are not compared with the default": src/testerkit/execution/sequence.py, check_calls (checks the values of params only)
Runs (the project of sequences/called-sequences):
- usb_board, power_board, input_range: the output on the page
- supply: high: refused; supply: [low] in sweeps: validate OK, the run starts, power_on gets the text
- a parameter passed on with {param: supply}: reaches the called sequence
- a called sequence with setup and cleanup, swept: both run for each value
- supply in params and sweeps: the sweep applies
Runs after the reading review (daebbc7a, one simulated project for all pages):
- motor_board, input_range; max_current 0.05 in input_range: with on_fail: stop only 10.8 V ran, then power_off; without it all three voltages ran
Open issues that change this page: none known; the unchecked swept value is reported, without a number
