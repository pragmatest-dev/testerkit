# reference/capability-cookbook
Checked: d3a8a21b
Code:
- src/testerkit/models/capability.py
- src/testerkit/models/enums.py
Decisions: none
Claims:
- "only one of them" (names), overlapping bands, one kind of attribute value: validators in models/capability.py
- the usual names: no list in the code; the datasheets skill uses operating_temperature and warmup_time, the others were in the old page reference/instruments/schema
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- each entry in a definition file: testerkit validate OK
- the first entry without GELT: refused, bands overlap at frequency = 100
- a definition with attributes at the top level, one with a made-up name: testerkit validate OK
