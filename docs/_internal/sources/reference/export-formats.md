# reference/export-formats
Checked: d3a8a21b
Code:
- src/testerkit/cli/runs.py
- src/testerkit/data/exporters/
- src/testerkit/reports/core.py
- src/testerkit/execution/run_scope.py
Decisions: Y304, Y328, Y345, Y346
Claims:
- one step entry with the worst outcome of its vectors and passes: StepEnds in data/exporters/_helpers.py
- output of a step without conditions: execution/run_scope.py, log_measurement
- STDF flags, bins, times, JOB_REV: exporters/stdf.py; bit meanings from the STDF V4 specification (Teradyne), PTR and PRR records
- STDF test number: exporters/_stdf_test_number.py and stdf.py, _counted_values; Y304
- STDF "a reading taken in a pytest fixture has no stable number yet": issue #325
- STDF params of fixtures and pytest_generate_tests: the plan's `stdf_values` holds their numbers, texts and bools (pytest_plugin/hooks.py, _plan_params; data/_json_safe.py, is_simple), and stdf.py, _counted_values counts those and warns for any other
- STDF sequence step `params:` don't count: they are bound to the test's arguments, with no pytest parametrization (pytest_plugin/hooks.py, _test_step)
- STDF before or after a `vectors` loop, a fixture's value counts under a name that the test's own sweep has: stdf.py, _counted_values takes it from the vector around the loop (seen in a run)
- STDF vectors of a harness inside a test share a number: the plan holds nothing for them (execution/harness.py, run_vector)
- STDF a reading before or after a test's own loop has no value of that sweep: `_counted_values` drops the test's own sweep names for a reading with no vector, or in the vector that holds the loop's vectors (stdf.py, on_event and _counted_values)
- STDF a swept name configured before the test's own `vectors` loop reaches the loop vectors' inputs (execution/harness.py, _emit_vector_started reads the live context)
- STDF which sweep values count: the plan's `stdf_values` (pytest_plugin/hooks.py, _plan_sweep_values; data/_json_safe.py, keeps_value)
- STDF PCR: stdf.py, _write; its fields and "missing" values: STDF V4 specification, PCR record; Semi_ATE PCR.fields
- STDF 255 characters, codes and unit spellings: exporters/stdf.py, _stdf_text and _record; the ends of a text are coded because the Semi-ATE-STDF library strips them (STDR.set_value, C*n)
- large whole numbers: data/exporters/json_exporter.py, _jsonable; hdf5.py, _h5_attr; tdms.py, _column; tests/test_data/test_large_whole_numbers.py; Y342
- report fields: reports/core.py, ReportData; step_notes lists every step: _load_step_notes
- empty facts without measurements: reports/core.py, _load_extras_from_parquet
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- all formats, read back with h5py, npTDMS, asammdf and a record dump of the STDF
