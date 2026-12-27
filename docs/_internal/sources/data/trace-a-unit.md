# data/trace-a-unit
Checked: 9edc7f8b
Code:
- src/testerkit/cli/runs.py
- src/testerkit/sbom.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/queries.py
- src/testerkit/ui/pages/uuts/list.py
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/reports/core.py
Decisions: as data/traceability
Claims:
- "It can't filter by serial number": src/testerkit/cli/runs.py, runs (options)
- the UUTs screen: src/testerkit/ui/pages/uuts/list.py, uuts_page; "the newest 100 other runs": src/testerkit/ui/pages/results/detail.py, _load_unit_history
- "installed when you run this command": src/testerkit/sbom.py, generate_cyclonedx, _installed_packages
- "at the time of the run": src/testerkit/environment.py, _read_top_level_deps; src/testerkit/sbom.py, environment_from_parquet
- "the latest 50 runs": src/testerkit/analysis/runs_query.py, RunsQuery.list_recent
Runs:
- testerkit runs, show -f html, show -f json, show --env, sbom -o and the Python example on the runs of data/traceability: the output on the page (columns narrowed)

- 2026-12-25: commands `testerkit runs` (filters), `testerkit events` and `testerkit channels` run on main f1fa48c8 (src/testerkit/cli/runs.py, src/testerkit/cli/reads.py).
