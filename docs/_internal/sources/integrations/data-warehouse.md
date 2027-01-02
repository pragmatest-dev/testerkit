# integrations/data-warehouse
Checked: d3a8a21b
Code:
- src/testerkit/data/backends/parquet.py
- src/testerkit/data/schemas.py
- src/testerkit/data/schema_versions.py
Decisions: point 18 (the file format stays documented)
Claims:
- file name and folder: data/backends/parquet.py, ParquetBackend.save_test_run
- columns: data/schemas.py
- the old folder `data/runs/runs`: src/testerkit/data/_index_epoch.py, runs_scan_roots
- version 0.2: data/schema_versions.py, CURRENT_SCHEMA_VERSION
- added columns within a version: src/testerkit/data/schemas.py, ADDITIVE_RUN_COLUMNS
Runs (one project, simulated instruments):
- the script on one day with runs from pytest, the client and the harness: number of measurements the same as the sum of num_measurements in RunsQuery
- the schema version command
- not run: an import into a warehouse
- DuckDB on two files, the first without two columns: without union_by_name the columns are missing from the result, with it they are there
