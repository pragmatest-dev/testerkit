# stations/matching
Checked: daebbc7a
Code:
- src/testerkit/matching/service.py
- src/testerkit/pytest_plugin/phase_check.py
Decisions: Y207, Y218 (10), Y218 (31)
Claims:
- the compared fields, no accuracy: src/testerkit/matching/service.py, match_capabilities, capability_satisfies (default depth is RANGE)
- a value in the characteristic's own bands isn't compared: src/testerkit/matching/service.py, capability_satisfies reads signals only
- one use per channel, in file order: src/testerkit/matching/service.py, match_capabilities
- the result words: src/testerkit/matching/service.py, find_all_station_matches
- gaps and unchecked, the two cases not reported: src/testerkit/matching/service.py, _band_findings, _range_point
- a run doesn't match: src/testerkit/pytest_plugin/phase_check.py, _band_problems is the only use, for bands_covered
Runs:
- buck_3v3 against bench_1 and bench_2, with the files on the page
- ripple at 15 kHz as frequency and as switching_frequency: the texts on the page
- 50 V in bands against a 10 V meter: matched; in signals: missing
- two rails with one channel, two channels, two meters
- handheld meter with negative low and the BD-65 of write-a-definition on bench_2: compatible; bench_1 66 %
