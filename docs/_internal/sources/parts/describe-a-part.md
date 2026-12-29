# parts/describe-a-part
Checked: 9ca1bf40
Code:
- src/testerkit/models/part.py
- src/testerkit/models/capability.py
- src/testerkit/execution/limits.py
- src/testerkit/cli/validate.py
Decisions: Y31, Y291
Claims:
- low and high, nominal with accuracy, a band with one end: src/testerkit/execution/limits.py, _calculate_bounds
- datasheet is not opened: no reader of PartDefinition.datasheet in src/testerkit/
Runs (a copy of examples/06-station-instruments, instruments simulated):
- the file on the page, joined: validate OK; the limits on the page (temperature 25 and 85, idle_current with only high)
- a loop over connections with a sweep of temperature, no chamber in the test: the limits on the page, so the sweep only states the temperature
