# parts/characteristics
Checked: f1fa48c8
Code:
- examples/05-part-spec/parts/buck_3v3.yaml
- src/testerkit/models/capability.py
- src/testerkit/models/part.py
- src/testerkit/models/enums.py
- src/testerkit/execution/limits.py
- src/testerkit/matching/service.py
- src/testerkit/pytest_plugin/autouse.py
Decisions: Y4, Y27, Y77
Claims:
- directions: src/testerkit/models/enums.py, Direction; src/testerkit/matching/service.py, _directions_compatible
- limits read bands, matching reads signals: src/testerkit/execution/limits.py, derive_limit; src/testerkit/matching/service.py
- unit in a band is not used, a band without a value has no ends: src/testerkit/execution/limits.py, derive_limit, _calculate_bounds (no issue yet)
- controls and attributes of a part are not compared: src/testerkit/matching/service.py, CapabilityRequirement
- qualifier is only a note: src/testerkit/models/capability.py, SpecQualifier; no reader in limits or matching
- datasheet_ref: src/testerkit/execution/limits.py, _build_spec_ref
- characteristics on a step: src/testerkit/pytest_plugin/autouse.py, _scope_characteristics
Runs (a copy of examples/06-station-instruments, instruments simulated):
- temperature 25, 85: the limits on the page; 105: errored
- only signals, no bands, and a linked limit: errored
- value 3300 with unit mV: limit 3234 to 3366 V
- a band with only a range: a limit without ends, passed
- qualifier typical: the same limit
- characteristics on a step with low and high in the limit: no characteristic saved; a limit of an unlisted characteristic: errored
- the output of the two bands is on describe-a-part
