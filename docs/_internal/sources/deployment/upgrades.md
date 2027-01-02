# deployment/upgrades
Checked: f1fa48c8
Code:
- src/testerkit/data/schema_versions.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/models/station.py
- src/testerkit/cli/schema_cmd.py
- src/testerkit/data/schemas.py
Decisions: Y71, Y157, Y304
Claims:
- "### Run files": src/testerkit/data/_index_epoch.py, runs_scan_roots; src/testerkit/cli/forward_cmd.py, _forward_runs_once; src/testerkit/data/retention.py, _why_kept; Y411
- the data formats: src/testerkit/data/schema_versions.py at the tags v0.6.0 and v0.7.0
- the notice: src/testerkit/analysis/runs_query.py, RefusedRunFiles.notice_lines
- retired settings: src/testerkit/models/station.py, _reject_keys
- what a new number means: src/testerkit/data/schema_versions.py (module docstring); added columns: src/testerkit/data/schemas.py, ADDITIVE_RUN_COLUMNS
- STDF test numbers, bins and flags after 0.7: src/testerkit/data/exporters/stdf.py, here and at the tag v0.7.0; Y304
- STDF characters outside ASCII after 0.7: stdf.py, _stdf_text; at 0.7.0 the Semi-ATE-STDF library wrote a space and stripped the ends; Y346
Runs:
- TesterKit 0.6.0 on a folder with runs in format 0.2: "No test runs found.", no other message; the current version lists them again
- TesterKit 0.6.0 from PyPI in its own environment (fails without filelock<3.21), init --tier bench, one run; then the current version in the same project: validate, runs, runs --refused, a refused start
- 0.6.0 again on the same folder: the old run is still listed
- testerkit schema refresh
Not run: pip install --upgrade, and the way back with before-upgrade.txt
