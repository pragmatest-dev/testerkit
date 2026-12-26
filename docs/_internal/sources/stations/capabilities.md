# stations/capabilities
Checked: daebbc7a
Code:
- src/testerkit/models/capability.py
- src/testerkit/models/enums.py
- src/testerkit/matching/service.py
- src/testerkit/ui/pages/designer/matching.py
Decisions: Y4, Y168
Claims:
- signals are found by name, units converted: src/testerkit/matching/service.py, capability_satisfies, _signal_range_contains
- attributes aren't compared: src/testerkit/matching/service.py, capability_satisfies
- readback: src/testerkit/ui/pages/designer/matching.py skips it; src/testerkit/matching/service.py, match_capabilities doesn't read it
- how accuracy adds up: src/testerkit/models/capability.py, AccuracySpec.total_uncertainty
- innermost band, partial overlap: src/testerkit/models/capability.py, select_band, check_band_list
- once per channel: src/testerkit/matching/service.py, _expand_capability
Runs:
- the file on the page: validate OK; band chosen at 3.3, 10, 24 and -24 V
- an undeclared channel and a misspelled name under when: load without a message
- a supply's readback listed before the meter covers the rail
- accuracy of an instrument isn't computed in a run: total_uncertainty is called only in src/testerkit/execution/limits.py, for a part's bands
