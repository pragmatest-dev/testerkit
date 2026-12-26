# parts/parts
Checked: f1fa48c8
Code:
- examples/05-part-spec/parts/buck_3v3.yaml
- src/testerkit/models/part.py
- src/testerkit/store.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/execution/identity.py
- src/testerkit/execution/metadata.py
- src/testerkit/cli/validate.py
Decisions: Y31, Y66, Y170, Y178
Claims:
- part_number is the file name if left out: src/testerkit/models/part.py, PartDefinition._default_part_number
- selection order, any case, the only file, several files: src/testerkit/pytest_plugin/helpers.py, _choose_part; src/testerkit/store.py, select_part_file
- a file without a revision serves every revision without its own file: src/testerkit/store.py, select_part_file
- two files with one number and revision: src/testerkit/store.py, select_part_file; src/testerkit/cli/validate.py, _check_duplicate_part_claims
- the reported number checks only: src/testerkit/execution/identity.py, check_reported_part; src/testerkit/pytest_plugin/hooks.py, _connect_unit
- the uses: src/testerkit/execution/limits.py, derive_limit; src/testerkit/execution/connections.py, _resolve_chars_to_connections; src/testerkit/store.py, check_fixture_fit; src/testerkit/matching/service.py, get_required_capabilities
- base: a characteristic or pin of the same name is replaced whole, the others remain: src/testerkit/store.py, merge_definition, _PART_KEYED_MAPS
- development is refused, other phases ask: src/testerkit/pytest_plugin/helpers.py, identity_prompts_allowed
Runs (a copy of examples/06-station-instruments, instruments simulated):
- one file, a number in lower case, an unknown number, two revisions with and without --uut-revision, an unknown revision: the output on the page
- no part file and --uut-part-number OTHER: the run starts without a check
- a file built with base and `revision: null`: chosen for revision C
- --uut-revision C with files for A and B: the message on the page
- testerkit part show buck_3v3_b: rail_3v3 replaced whole, pins and the other characteristics from buck_3v3
