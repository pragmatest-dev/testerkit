# operator-ui/versions
Checked: 5b49b606
Code:
- src/testerkit/config_history.py
- src/testerkit/ui/pages/versions.py
- src/testerkit/ui/pages/versions_urls.py
Decisions: Y398
Claims:
- what a version is, order, renames, runs of a committed file: config_history.py, load_history, _version_commits, _Lineage
- Current, runs of a changed file, uncommitted count, hidden values: config_history.py, _Placing, _Contents; config_versions.py, settings_fingerprint
- a file that cannot be read: config_history.py, _unreadable; ui/pages/versions.py, _summary
- dot colours: ui/pages/versions.py, _dot
- failed counts a unit by its newest run in the version: config_history.py, _units
- details, YAML not shown with a password or token: ui/pages/versions.py, _settings_tab; config_history.py, version_text, _masked; execution/redaction.py, redact_section
- reasons a version can't be used: config_history.py, reusable_text, _reusable_saved
- how a run is matched, unplaced runs: analysis/runs_query.py, configuration_runs (ended runs only); config_history.py, of_repository, load_history (unsaved_runs)
- one line or two values, runs instead of units: ui/pages/versions.py, _change, _used; static/run_configuration.css, .tk-ver-val
