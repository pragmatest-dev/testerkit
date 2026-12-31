# tests/inputs-and-outputs
Checked: 9ca1bf40
Code:
- examples/02-verify/tests/test_rail.py
- examples/02-verify/conftest.py
- examples/08-waveform-evidence/conftest.py
- examples/08-waveform-evidence/drivers/scope.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/autouse.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/execution/harness.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/limits.py
- src/testerkit/execution/verify.py
- examples/08-waveform-evidence/drivers/psu.py
- src/testerkit/instruments/observer.py
- src/testerkit/data/measurement_text.py
- src/testerkit/cli/runs.py
- src/testerkit/ui/pages/explore.py
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/ui/components/artifact_grid.py
Decisions: Y53, Y151, Y153, Y175
Claims:
- "the readings of each combination of inputs are drawn as a group of their own": src/testerkit/ui/pages/explore.py, module text (one cell per input set, one trend line per input set); docs/reference/operator-ui/measurements.md, Input set and Cell
- "The tests here leave the supply on": examples/02-verify/conftest.py, psu (no teardown); examples/08-waveform-evidence/conftest.py, psu
- "It only records", "The last value replaces earlier ones": src/testerkit/execution/harness.py, Context.configure; src/testerkit/execution/run_scope.py, end of the step (_configured_params)
- "TesterKit doesn't take inputs from such calls": src/testerkit/instruments/observer.py, InstrumentEventBuilder.set (an event, no input); run of examples/06-station-instruments
- "Record the value you set as the input, and the value you read back as an output", "would split those groups": issue 181; one cell per input set, as above
- "a list of numbers or of texts, a waveform, or a file", "A second observe with the same name replaces the first": src/testerkit/execution/harness.py, Context.observe, _stamp_observation; issue 125
- "The values of a sweep are recorded as inputs", parametrize, parameters of a sequence: src/testerkit/pytest_plugin/autouse.py, _testerkit_push_params; src/testerkit/pytest_plugin/helpers.py, item_vector_params
- "These inputs have no unit": issue 84; run below
- "configure doesn't select a band": src/testerkit/execution/limits.py, the error for a when: name that nothing supplies; run below
- "Run-level values", level="run": src/testerkit/execution/harness.py, Context._writes_run_record; the observe fixture has no level: src/testerkit/pytest_plugin/__init__.py, observe; issue 169
- "show leaves them out": src/testerkit/cli/runs.py, show; issue 142
- "stores the samples separately and saves a reference to them": src/testerkit/execution/harness.py, Context.observe
- "The run's page shows the link": src/testerkit/ui/pages/results/detail.py, the Saved column; src/testerkit/ui/components/artifact_grid.py, captures_by_step, files_by_step
- "linked to every measurement that the same test makes under the same condition": src/testerkit/ui/pages/results/detail.py, _build_meas_rows; src/testerkit/ui/components/artifact_grid.py, SavedBy (step, retry and vector, no name or order)
- "The supply driver there has no call to switch the output on": examples/08-waveform-evidence/drivers/psu.py, PSU
- "An unjudged number can also be saved with measure", "That screen draws no outputs": src/testerkit/execution/verify.py, _perform_measure; src/testerkit/ui/pages/explore.py, measurement picker
- "show leaves out the units", "The saved run has them": src/testerkit/data/measurement_text.py, values_text, conditions_text; units in the saved run file, run below
- "This simulated supply always reports 5 V": examples/02-verify/conftest.py, psu
Runs:
- pytest tests/test_conditions.py (copy of examples/02-verify), then testerkit show <run id>: the first output, lines left out
- the same with the session fixture in conftest.py: show unchanged; testerkit export <run id> -f json: the run_inputs and run_outputs lines
- pytest tests/test_rail.py::test_rail_holds_across_input, then testerkit show <run id>: the output under "Automatic inputs"
- pytest tests/test_overshoot.py (copy of examples/08-waveform-evidence), then testerkit show <run id>: the output under "Linked evidence", lines left out
- configure twice with a measure after each: both measurements at the last value; observe twice: the last value, no warning
- inputs and outputs before and after a failing verify, and before an OSError: those before are saved, those after are not
- configure and observe with level="run" in a test: saved on the run; observe(..., level="run"): TypeError
- parametrize over two arguments, a default argument, a swept value configured again with a unit: recorded, not recorded, recorded with the unit
- a sequence with params of its own, a step with params and a step with a sweep: the first on the run, the others on their measurements
- a limit with bands on vin: with configure only, pytest refuses the run ("has no value source"); with parametrize the band applies
- observe with text, a yes/no, a list, bytes and a Path: saved, the last three as an address
- one test of examples/06-station-instruments: the reading of dmm is an output with an address, psu.set_voltage is no input
