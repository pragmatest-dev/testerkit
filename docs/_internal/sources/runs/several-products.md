# runs/several-products
Checked: 9edc7f8b
Code:
- src/testerkit/store.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/execution/profiles.py
- src/testerkit/execution/identity.py
- src/testerkit/models/project.py
Decisions: Y178, Y69, Y90
Claims:
- "used for any revision that has no file of its own": src/testerkit/store.py, select_part_file
- "A profile can't name the part": src/testerkit/models/project.py, ProfileConfig
- part and fixture, station and profile: src/testerkit/store.py, check_fixture_fit; src/testerkit/execution/profiles.py, validate_phase_wiring; src/testerkit/pytest_plugin/hooks.py, _check_station_wiring
- development refuses, other phases ask, not with CI: src/testerkit/pytest_plugin/helpers.py, _choose_part, identity_prompts_allowed
- the reported identity: src/testerkit/execution/identity.py, read_reported_identity, check_reported_part, resolve_serial
- `base`, `sequence`, `stations` and the fixture's `parts` take file names: src/testerkit/store.py, find_definition_file, check_fixture_fit
- designator and net: src/testerkit/models/part.py; pct_reading: src/testerkit/models/capability.py
- with CI set the question is refused: src/testerkit/pytest_plugin/helpers.py, ask_identity
Runs (a new project with the files on the page, a sensor board and simulated drivers):
- the command on the page: header and limit on the page
- no part number, no revision, unknown number, unknown revision, sensor board with the power board's profile, station not listed: refused
- the same without revision or part number in another phase, CI set: refused, the question named
- revision A chosen for a 3.0 V board: judged with 3.234 to 3.366 V
- the sensor board's sequence with PB-100 and no profile: runs
- no profile: every test function is collected; with default_profile: it applies
- a driver that reports another revision or part number: refused before the instruments connect; with --mock-instruments: no check
- a setup step that compares context.run.uut with a fixed identity: the next steps don't run, cleanup does, run errored
