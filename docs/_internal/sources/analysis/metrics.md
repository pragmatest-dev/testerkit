# analysis/metrics
Checked: 9ca1bf40
Code:
- src/testerkit/cli/metrics.py
- src/testerkit/cli/_time.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/analysis/steps_query.py
- src/testerkit/data/_runs_duckdb_daemon.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: Y223 (phase filter), Y408 (counted by station_hostname and station_definition), Y211 (station filter is station_hostname; docs/_internal/explorations/sequences-and-yaml.md)
Claims:
- options and wildcards: cli/metrics.py, _base_filters; measurements_query.py, _build_filter_clauses, _in_or_eq; none in the Pareto by part and step: data/_sql_helpers.py, multi_filter_clauses
- whole station days: measurements_query.py, _STATION_DAY; cli/_time.py, resolve_since_until
- yield, trend and retest rate count attempts from the run index, with or without readings: measurements_query.py, _RUN_CTES, _ATTEMPT
- DPMO, Ppk and Pareto by measurement count readings: measurements_query.py, meas_agg, _PPK_SQL, _PARETO_SQL; _runs_duckdb_daemon.py, _create_views (measurement_facts)
- Pareto by part and step counts ended runs: runs_query.py and steps_query.py, pareto
- the development rule: measurements_query.py, _effective_phase; other_phase_runs_in_view (metrics that count runs), other_phase_in_view (Ppk, Pareto by measurement)
- 30 days and the phases listed: metrics_page.py, _initial_filter_state, _PHASES
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- summary, --test-phase all and development, a part with only development runs
- --since 1h late in the evening in Denver: No data found; TZ=Europe/Berlin with and without --utc
