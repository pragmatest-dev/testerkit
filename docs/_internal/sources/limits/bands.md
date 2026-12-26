# limits/bands
Checked: 9edc7f8b
Code:
- src/testerkit/models/test_config.py
- src/testerkit/models/capability.py
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/sequence.py
Decisions: Y34, Y23, Y81
Claims:
- what a band takes over: src/testerkit/execution/sidecar.py, _inherit (issue 90: nominal and guardband are not taken over)
- no bands in a call: src/testerkit/models/test_config.py, Limit, extra forbid (issue 159)
- every step has to supply the condition of a band at the top: src/testerkit/execution/sequence.py, check_when_names (issue 154)
- the forms of when, all have to hold: src/testerkit/models/capability.py, parse_when_value, band_matches
- shared edge, partial overlap, identical bands: src/testerkit/models/capability.py, check_band_list
- the narrowest band, order has no effect: src/testerkit/models/capability.py, select_band; reason: Y34
- a gap before the first test in a sequence: src/testerkit/execution/sequence.py, check_when_names; at the reading otherwise: src/testerkit/execution/sidecar.py, resolve_limit_config; reason: Y23
- the fallback: src/testerkit/execution/sidecar.py, resolve_limit_config; src/testerkit/models/test_config.py, has_direct_policy
- a band is narrower when it lies wholly inside the other, also with several conditions or a list: src/testerkit/models/capability.py, select_band, _box_within
Runs (the example project of limits/vary-a-limit, instruments simulated):
- the first file at 25 and 85: the output on the page; the same with the bands swapped
- a band -40 to 85 around a band 0 to 50, at -20, 25 and 85: 0.08, 0.05, 0.08
- both bands include 50; 0 to 60 beside 40 to 85: refused, the message on the page for the first
- 105 without a fallback: stops before the first test; with high 0.1: judged by 0.1; from a marker, without a sequence: saved as errored
- text, a list, two conditions, GT: as in the table
- bands on a step, at the top, in a profile, in the marker: applied; at the top with a step that lacks the condition: refused
- mode heavy, light and sleep at 25 and 85: 2, and 1.8 at 85 for heavy; 1 for light; 0.7 for sleep
