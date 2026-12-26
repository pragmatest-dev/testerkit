# runs/run-selection
Checked: 67b1c66c
Code:
- src/testerkit/copies.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/execution/profiles.py
- src/testerkit/execution/_state.py
- src/testerkit/execution/connections.py
- src/testerkit/models/project.py
- src/testerkit/models/station.py
- src/testerkit/store.py
- examples/07-profiles/testerkit.yaml
- examples/07-profiles/stations/bench_01.yaml
Decisions: Y31, Y62, Y90, Y96, Y97, Y118, Y119, Y132, Y139, Y167, Y178, Y189, Y201, Y219, Y220, Y223
Claims:
- "never picks one of several files that fit", "When several files fit equally": Y96 (its recorded reason)
- "Neither is used just because it is the only one": Y132, Y96
- order for the profile: src/testerkit/execution/profiles.py, resolve_default_profile
- order for the station, the hostname in a station file or in an asset: src/testerkit/copies.py, choose_station, _by_hostname
- "not counting a base without bench details" (no hostname, location, instrument address or serial number, no asset): src/testerkit/store.py, station_templates; src/testerkit/copies.py, choose_station
- "the terminal lists them": src/testerkit/pytest_plugin/hooks.py, pytest_report_header (profiles not with --no-test-profile); src/testerkit/pytest_plugin/helpers.py, no_sequence_tip
- order for the part, "a profile can't name one", "give --uut-part-number and --uut-revision": src/testerkit/pytest_plugin/helpers.py, _choose_part; src/testerkit/store.py, select_part_file; src/testerkit/models/project.py, ProfileConfig
- order for the sequence, "one with step settings but no sequence means a plain pytest run" (Y201): src/testerkit/pytest_plugin/helpers.py, _choose_sequence
- order for the fixture: src/testerkit/pytest_plugin/helpers.py, _explicit_fixture, decide_implicit_fixture
- "A fixture fits": src/testerkit/store.py, check_fixture_fit; src/testerkit/execution/profiles.py, validate_phase_wiring; src/testerkit/pytest_plugin/helpers.py, _fitting_fixtures
- "only if a selected test asks for it": src/testerkit/pytest_plugin/helpers.py, item_needs_fixture (pins, fixture_manager or testerkit_connections)
- "A test that only loops over context.connections doesn't": src/testerkit/execution/connections.py, ConnectionIterator; Y139
- order for the phase, "--test-phase development" first, only when typed for this start: src/testerkit/pytest_plugin/helpers.py, requested_test_phase
- "development refuses, other phases ask": src/testerkit/pytest_plugin/helpers.py, identity_prompts_allowed, _pick_among; the part can't be a required input: src/testerkit/models/project.py, REFUSED_INPUT_KEYS
- entries of the sequence joined by "or", --no-sequence: src/testerkit/pytest_plugin/helpers.py, _choose_sequence, _check_step_ids
- "which only checks the choice", "the named fixture doesn't fit": src/testerkit/pytest_plugin/hooks.py, _check_station_wiring; Y90
- "in place of the profile's fixture gives a warning": src/testerkit/pytest_plugin/helpers.py, _explicit_fixture
- the reasons: src/testerkit/copies.py, StationChoice.reason; src/testerkit/execution/_state.py, add_selection_line; the phase line has no reason: src/testerkit/pytest_plugin/helpers.py, phase_line
Runs (copies of examples/07-profiles with their own data folder; its default_ settings removed or changed for each case):
- pytest --uut-serial=SN001 --no-test-profile: the output on the page, lines left out
- the same with a second station file and no default_station: the refusal on the page
- a station file with this computer's hostname and default_station naming another: the first is used; --station beats both; a station not in the profile's stations: is refused
- default_station, default_sequence, default_fixture or default_profile naming no file: refused, also with one station file; an unused default_station is not checked
- a station file that another one names as base:, without address or location: not counted, the other is "the only station definition"
- two part files: refused in development, also in a terminal; asked in characterization; two revisions of one number: refused until --uut-revision is given
- a test with pins: the only fixture that fits is used, chosen by the part's parts: list; two fit: refused in development, asked in characterization, refused with CI set; a test without pins: no fixture, unless one is named
- context.connections without a named fixture: ConfigError in the step, run errored
- --sequence, a sequence file or one of its steps as the path, a test path, --no-sequence, each with and without a profile that names a sequence: as on the page
- a profile with steps: and no sequence:, with default_sequence set: plain pytest run; with --sequence: refused
- two files with one part number, --uut-revision alone: refused
- one file of each kind, no default_ settings, --sequence rail: no fixture chosen, the first step fails with the fixture error
- --test-phase with a profile of another phase: refused; --test-phase development: runs
- --fixture with a profile that names another: warning, the option is used
- pytest -q: only the fixture and phase lines (src/testerkit/pytest_plugin/hooks.py, pytest_report_collectionfinish)
- --sequence with the file of another sequence, two sequence files: refused; a sequence file that the profile also names: runs
- default_fixture for another part, another fixture fits, no test needs one: refused
- two part files, a test that uses no part: refused
- --station-serial of another station than --station: refused; two station files with this computer's hostname: refused
