# reference/run-file
Checked: d3a8a21b
Code:
- src/testerkit/data/schemas.py
- src/testerkit/data/backends/parquet.py
- src/testerkit/data/_catalog_keys.py
- src/testerkit/execution/metadata.py
- src/testerkit/data/_json_numbers.py
- src/testerkit/data/data_dir.py
Decisions: point 18 (format documented, no SQL)
Claims:
- columns and types: data/schemas.py, RUN_ROW_SCHEMA
- value types: data/schemas.py and the writer of inputs and outputs
- NaN and infinity: src/testerkit/data/_json_numbers.py, wrap_numbers; src/testerkit/data/backends/_row_helpers.py
- whole numbers outside 64 bits: src/testerkit/data/backends/_row_helpers.py, _io_entry, int_value; value_json: _json_numbers.py, dumps_numbers; tests/test_data/test_large_whole_numbers.py; Y342
- "in `data/runs/runs/`", "still reads them": src/testerkit/data/_index_epoch.py, runs_scan_roots; src/testerkit/data/backends/parquet.py, run_file_path
- machine_id: src/testerkit/data/data_dir.py, get_or_create_machine_id
- "replaced with `_` in the name", "a very long serial number is cut there": src/testerkit/data/_catalog_keys.py, file_name_part; src/testerkit/data/backends/parquet.py, _run_parquet_filename
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- the script on the page; schema, metadata and row kinds read with pyarrow
- a vector with NaN and infinity in a list and a dict: value_json as on the page; machine_id in the file is the one in the folder TESTERKIT_HOME
