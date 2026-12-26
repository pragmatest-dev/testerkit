# parts/describe-a-part
Checked: f1fa48c8
Code:
- src/testerkit/models/part.py
- src/testerkit/models/capability.py
- src/testerkit/execution/limits.py
- src/testerkit/cli/validate.py
Decisions: Y31
Claims:
- value with accuracy, the middle and half the width, LE and GE without accuracy: src/testerkit/execution/limits.py, _calculate_bounds
- datasheet is not opened: no reader of PartDefinition.datasheet in src/testerkit/
Runs (a copy of examples/06-station-instruments, instruments simulated):
- the file on the page, joined: validate OK; the limits on the page (temperature 25 and 85, idle_current with LE)
- value 3.325 with absolute 0.125: 3.2 to 3.45
- value 0.03 with GE: a limit with only a low end
- a loop over connections with a sweep of temperature, no chamber in the test: the limits on the page, so the sweep only states the temperature
