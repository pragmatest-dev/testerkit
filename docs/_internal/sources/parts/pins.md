# parts/pins
Checked: f1fa48c8
Code:
- examples/05-part-spec/parts/buck_3v3.yaml
- src/testerkit/models/part.py
- src/testerkit/models/test_config.py
- src/testerkit/execution/connections.py
- src/testerkit/parts/context.py
- src/testerkit/store.py
- src/testerkit/ui/pages/designer/matching.py
Decisions: Y27, Y114, Y233
Claims:
- one of pin, pins, net, signal_group is required; ranges: src/testerkit/models/part.py, PartCharacteristic
- a loop uses pin and pins only: src/testerkit/execution/connections.py, _resolve_chars_to_connections
- a connection serves pins with the same net: src/testerkit/models/test_config.py, FixtureDefinition.connection_for_pin
- a wrong pin in a fixture: src/testerkit/store.py, check_fixture_fit
- types: src/testerkit/ui/pages/designer/matching.py, get_compatible_channels_for_pin; no reader in a run
- the designator is saved for a reading named after a characteristic: src/testerkit/parts/context.py, PartContext.get_pin_info (no issue yet)
Runs (a copy of examples/06-station-instruments, instruments simulated):
- a misspelled pin: validate OK, errored with a loop, passed without one
- a characteristic with only a net: errored in a loop
- two pins on one net, one connected: one connection in the loop
- two supply outputs on pins of one net: validate OK
- the saved fields: from testerkit show -f json
- verify("rail_3v3", ...) without a loop: uut_pin TP2
- verify("rail_3v3", ...) in a project without a fixture: uut_pin TP2 in the report
