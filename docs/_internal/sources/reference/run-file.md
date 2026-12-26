# reference/run-file
Checked: d3a8a21b
Code:
- src/testerkit/data/schemas.py
- src/testerkit/data/backends/parquet.py
- src/testerkit/execution/metadata.py
Decisions: point 18 (format documented, no SQL)
Claims:
- columns and types: data/schemas.py, RUN_ROW_SCHEMA
- value types: data/schemas.py and the writer of inputs and outputs
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- the script on the page; schema, metadata and row kinds read with pyarrow
