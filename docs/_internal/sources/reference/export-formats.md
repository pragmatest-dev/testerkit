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
- report fields: reports/core.py, ReportData; step_notes lists every step: _load_step_notes
- empty facts without measurements: reports/core.py, _load_extras_from_parquet
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- all formats, read back with h5py, npTDMS, asammdf and a record dump of the STDF
