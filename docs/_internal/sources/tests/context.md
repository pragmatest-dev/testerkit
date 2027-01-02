# tests/context
Checked: 9ca1bf40
Code:
- src/testerkit/execution/harness.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/sidecar.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/connections.py
- src/testerkit/data/models.py
- src/testerkit/models/station.py
- src/testerkit/models/part.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/autouse.py
- src/testerkit/pytest_plugin/hooks.py
- examples/06-station-instruments/testerkit.yaml
- examples/06-station-instruments/stations/bench_01.yaml
- examples/06-station-instruments/parts/buck_3v3.yaml
- examples/06-station-instruments/drivers/psu.py
Decisions: Y153, Y228, Y395, Y410
Claims:
- "gives a test what is active right now": src/testerkit/pytest_plugin/__init__.py, context, _test_context; Y153 (one context for every level)
- "context.run", "context.station", "context.part": src/testerkit/execution/harness.py, Context.run, Context.station, Context.part
- "SN001 was given when the tests were started", "development is the default phase", "an empty string when none was given": src/testerkit/data/models.py, TestRun, UUT; src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial
- "the connections selected for this test", "Each is None when there is none": src/testerkit/pytest_plugin/autouse.py, _testerkit_resolve_connections; src/testerkit/execution/connections.py, ConnectionIterator
- "may need the test's condition before the test starts", "When neither sets it": src/testerkit/pytest_plugin/autouse.py, _testerkit_push_params; src/testerkit/execution/harness.py, Context.inputs
- "the limit that verify would use", "A limit written in the verify call is not found": src/testerkit/execution/harness.py, _Limits; src/testerkit/execution/run_scope.py, _resolve_measurement_limit
- "If no band fits and the limit has no values outside its bands": src/testerkit/execution/sidecar.py, resolve_limit_config
- "the fixture runs before the loop and gets 5.0": src/testerkit/pytest_plugin/__init__.py, vectors, _VectorIterator
- "the example otherwise runs only the tests of its sequence": examples/06-station-instruments/testerkit.yaml, default_sequence
- "true the first time, and when the value differs from the last one the test asked about", "If it was true and the test then stops with an error or a failed assert": src/testerkit/execution/harness.py, ChangeMemory, attempt_broke; Y228
- "or a skip doesn't cause that": src/testerkit/pytest_plugin/autouse.py, note_break; issue 107
- "context.last": src/testerkit/execution/harness.py, Context.last
- "A name that was never set has not changed", "Fixtures": src/testerkit/execution/harness.py, Context.changed, Context.last; src/testerkit/config_errors.py, warn_unknown_name; tests/test_pytest_plugin/test_unknown_names.py, test_context_same_things.py; Y395, Y410
- "The examples here leave the supply on": examples/06-station-instruments/drivers/psu.py, PSU.disconnect (no output off)
Runs (copy of examples/06-station-instruments, --no-sequence unless said):
- pytest -s tests/test_context.py tests/test_settling.py --uut-serial=SN001: the outputs on the page; without -s: no printed text
- the supply fixture with a swept test and with one without vin: the swept value, 5.0; with an error or a failed assert in a second execution that saw no change: changed stays false
- a project with only testerkit.yaml: serial empty, phase development, station, part and connections None
- limits with bands on vin: another limit at each voltage; for a name whose limit is only in the verify call, or that has none: KeyError, and None from get (tests/test_pytest_plugin/test_context_limits.py)
- context.inputs.get in a fixture of a swept test: the swept value; of a test without a sweep: the second value; in a test with a parameter from a sequence step: the value
- the supply fixture in a test that loops with vectors: 5.0, before the loop
- limits with bands on vin of which none fits: ConfigError
- pytest -s tests/test_context.py without --no-sequence: refused, the test is no step of sequence rail
- a sweep marker or a step parameter that names no argument of the test: refused before the run
- changed after a missed limit: false; after an OSError: true; on a retry after an OSError: true; after a skip: false
- changed and last with a name that does not exist: false with a warning, None (tests/test_pytest_plugin/test_unknown_names.py)
