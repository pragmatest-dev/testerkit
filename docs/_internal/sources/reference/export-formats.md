# reference/export-formats
Checked: d3a8a21b
Code:
- src/testerkit/cli/runs.py
- src/testerkit/data/exporters/
- src/testerkit/reports/core.py
- src/testerkit/execution/run_scope.py
Decisions: none
Claims:
- one step entry with the worst outcome of its vectors and passes: StepEnds in data/exporters/_helpers.py
- output of a step without conditions: execution/run_scope.py, log_measurement
- STDF flags, bins, times, JOB_REV: exporters/stdf.py; bit meanings from the STDF V4 specification (Teradyne), PTR and PRR records
- STDF test number: exporters/_stdf_test_number.py and stdf.py, _sweep_values; Y304
- STDF "a reading taken in a pytest fixture has no stable number yet": issue #325
- STDF fixture params and pytest_generate_tests share a number: the run's plan holds no sweep for them (stdf.py, _read_plan); the vectors of a harness inside a test likewise (execution/harness.py, run_vector)
- STDF a reading before or after a test's own loop has no value of that sweep: `_sweep_values` drops the test's own sweep names for a reading with no vector, or in the vector that holds the loop's vectors (stdf.py, on_event and _sweep_values)
- STDF a swept name configured before the test's own `vectors` loop reaches the loop vectors' inputs (execution/harness.py, _emit_vector_started reads the live context)
- STDF sweep values that are objects: data/_json_safe.py, json_safe (repr)
- STDF 255 characters and non-ASCII: what the Semi-ATE-STDF library writes into a C*n field
- report fields: reports/core.py, ReportData; step_notes lists every step: _load_step_notes
- empty facts without measurements: reports/core.py, _load_extras_from_parquet
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- all formats, read back with h5py, npTDMS, asammdf and a record dump of the STDF
