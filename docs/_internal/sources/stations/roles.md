# stations/roles
Checked: daebbc7a
Code:
- examples/06-station-instruments
- src/testerkit/execution/sequence.py
- src/testerkit/execution/profile_steps.py
- src/testerkit/execution/role_clashes.py
- src/testerkit/models/sequence.py
- src/testerkit/models/project.py
- src/testerkit/data/schemas.py
Decisions: Y46, Y60, Y156, Y163, Y226
Claims:
- "Define an instrument in one place": src/testerkit/execution/role_clashes.py, conftest_clashes, role_clash
- the sequence's list is checked: src/testerkit/execution/sequence.py, check_declared_roles
- "A profile can translate only names in the sequence's roles list": src/testerkit/execution/profile_steps.py, apply_profile_interface
- "With a list, a step can name only roles in it": src/testerkit/execution/sequence.py, check_roles, translate_roles
- "an entry replaces the step's entry of the same name", "name: null removes one": src/testerkit/execution/profile_steps.py, override_step
- what is saved per role: src/testerkit/data/schemas.py, _INSTRUMENT_STRUCT
Runs:
- the page's station, test, sequences and profile, simulated: refused without the profile, passed with it; the JSON report has dmm_out as connected
- both.yaml: two steps passed
- dmm to meter to dmm_out through a step and a profile: passed
- a profile step that names a station role past the list: refused
- a role my-dmm loads; a plain run without dmm: fixture 'dmm' not found
- both.yaml with test_voltage and v_dc: two steps passed, 3.31 V and 5.02 V
