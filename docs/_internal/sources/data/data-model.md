# data/data-model
Checked: d23454b9
Code:
- examples/04-sequence/sequences/rail.yaml
- examples/04-sequence/sequences/flow.yaml
- examples/04-sequence/tests/test_rail.py
- examples/04-sequence/conftest.py
- examples/04-sequence/testerkit.yaml
- examples/06-station-instruments/sequences/rail.yaml
- examples/06-station-instruments/stations/bench_01.yaml
- examples/06-station-instruments/fixtures/buck_3v3_bench.yaml
- src/testerkit/data/backends/parquet.py
- src/testerkit/data/schemas.py
- src/testerkit/data/models.py
- src/testerkit/data/ref.py
- src/testerkit/data/backends/_event_accumulator.py
- src/testerkit/data/backends/_row_helpers.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/harness.py
- src/testerkit/execution/instrument_events.py
- src/testerkit/models/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/reservation.py
- src/testerkit/pytest_plugin/run_instruments.py
- src/testerkit/execution/verify.py
Decisions: Y151, Y58, Y42, Y175
Claims:
- "always reads 3.31 V", "both simulated": examples/04-sequence/conftest.py, dmm, psu; examples/04-sequence/testerkit.yaml, mock_instruments
- "saved as one file": src/testerkit/data/backends/parquet.py, materialize_run_to_parquet
- "describes how a failed measurement affects the levels above it": src/testerkit/execution/run_scope.py, log_measurement, finalize; src/testerkit/data/models.py, escalate_outcome
- "A step contains measurements, directly or inside vectors, and can contain other steps": src/testerkit/data/backends/_event_accumulator.py, _build_step_results_from_events, _build_vector_results_from_events, _partition_measurements
- "the verdict on each level": src/testerkit/data/schemas.py, RUN_ROW_SCHEMA (run_outcome, step_outcome, vector_outcome), _MEASUREMENT_STRUCT (outcome)
- "what is true for the whole test of the unit": src/testerkit/data/schemas.py, RUN_ROW_SCHEMA; src/testerkit/data/backends/_row_helpers.py, run_context_from_run_started
- "Several units tested at the same time get one run each": src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial; run of examples/12-parallel-sites recorded in the sources of get-started/index
- "a test, an action, a prompt to the operator, or a call of another sequence": src/testerkit/models/sequence.py, TestStepConfig, ActionStep, PromptStep, SequenceStepConfig
- "a test class is a step that contains its tests": src/testerkit/pytest_plugin/hooks.py, _container_of
- "Each attempt of a retried step is saved as a step of its own": src/testerkit/data/backends/_event_accumulator.py, _step_key
- "A step that did not run is saved too": src/testerkit/data/backends/_row_helpers.py, _append_not_started
- "a vector for each set of values its sweep gives", "saved as a single vector": src/testerkit/pytest_plugin/helpers.py, item_vector_params; src/testerkit/execution/run_scope.py, begin_outer_vector
- "each called step is saved twice, once inside each vector": src/testerkit/data/backends/_event_accumulator.py, _step_key (vector_outer_index)
- "belongs to the vector that was running when it was taken, or to the step": src/testerkit/data/backends/_event_accumulator.py, _partition_measurements, _build_step_results_from_events
- "Its value is empty if there was no reading": src/testerkit/data/models.py, Measurement.value; src/testerkit/execution/verify.py, verify
- "The conditions ... are saved on the vector": src/testerkit/data/schemas.py, _MEASUREMENT_STRUCT (no inputs)
- "Both are saved on the vector that was running, or on the step", "The run has inputs and outputs of its own": src/testerkit/execution/harness.py, Context.configure, Context.observe; src/testerkit/execution/run_scope.py, record_run_input, record_run_output
- "the output holds a link to the stored data": src/testerkit/data/ref.py, classify_value; src/testerkit/execution/harness.py, Context.observe
- "a run lists the station's instruments": src/testerkit/execution/instrument_events.py, emit_instrument_events; src/testerkit/data/backends/_event_accumulator.py, fold_instrument_events
- "can also list the instruments reserved for its test": src/testerkit/pytest_plugin/run_instruments.py, item_roles, item_connections; src/testerkit/pytest_plugin/reservation.py, Take; src/testerkit/data/backends/_event_accumulator.py, _reserved_instrument_lookups
- "can name the role of the instrument that took it": src/testerkit/data/schemas.py, _MEASUREMENT_STRUCT; src/testerkit/execution/run_scope.py, _auto_traceability
Runs:
- pytest --uut-serial=SN001 (copy of examples/04-sequence): 7 passed, 1 rerun; the saved run file has the steps, vectors and measurements of the first tree, the errored first attempt of intermittent_glitch as its own step, and no instruments
- pytest --sequence flow --auto-confirm --uut-serial=SN002 (same copy): 10 passed, 1 rerun; the steps of rail saved as rail_checks/...; the answer of bench_temp saved as an output and as a measurement
- pytest --auto-confirm --uut-serial=SN001 (copy of examples/06-station-instruments): 9 passed; the run lists psu and dmm, the step idle_current lists psu only; v_rail has role dmm
- the same example with an instrument that no test takes added to the station: the run lists it, no step does
- a test project with a sequence with params, a call with params, a swept call, a swept and an unswept test class, a loop over the vectors fixture, fixed params on a step, and inputs and outputs set on a run, a step and a vector: each saved at the level the page names
