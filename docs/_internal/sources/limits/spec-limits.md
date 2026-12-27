# limits/spec-limits
Checked: 9edc7f8b
Code:
- examples/05-part-spec
- examples/06-station-instruments
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/limits.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/connections.py
- src/testerkit/pytest_plugin/autouse.py
Decisions: Y164, Y67, Y139, Y233, Y291
Claims:
- which value the limit uses, and the unit: src/testerkit/execution/sidecar.py, _resolve_single, _tolerance_limit, _window_limit
- characteristic alone: low and high, or nominal and accuracy: src/testerkit/execution/limits.py, derive_limit, _calculate_bounds
- characteristic in a verify call is only a label: src/testerkit/execution/run_scope.py, _resolve_measurement_limit (related to issue 85)
- a reading named like a characteristic: src/testerkit/execution/sidecar.py, resolve_characteristic_limit
- spec_ref: src/testerkit/execution/sidecar.py, _tolerance_limit (the characteristic's name replaces the written text, no issue yet); src/testerkit/execution/limits.py, _build_spec_ref
- the matching end: src/testerkit/execution/sidecar.py, _window_limit; src/testerkit/execution/limits.py, _calculate_bounds
- a loop without a fixture: src/testerkit/execution/connections.py, ConnectionIterator
- a fixture selected but no loop: src/testerkit/pytest_plugin/autouse.py, _testerkit_resolve_connections (no issue yet)
- only at its own pins: src/testerkit/execution/run_scope.py, _refuse_another_pin
- accuracy in a band of the part: src/testerkit/models/capability.py, SpecBand, AccuracySpec.total_uncertainty
Runs (copies of the examples, instruments simulated):
- every limit in the tables, value 3.35, accuracy pct_reading 3: as on the page
- limit={"characteristic": "rail_3v3"} in a call: 3.31 [passed], no limit
- example 06 with and without default_fixture: the messages on the page, shortened
- accuracy absolute 0.05: 3.25 to 3.35; pct_reading 2: 3.234 to 3.366
