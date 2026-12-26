# analysis/metrics
Checked: f1fa48c8
Code:
- src/testerkit/cli/metrics.py
- src/testerkit/cli/_time.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/analysis/steps_query.py
- src/testerkit/data/_runs_duckdb_daemon.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: Y223 (phase filter), Y211 (station filter is station_hostname; docs/_internal/explorations/sequences-and-yaml.md)
Claims:
- options and wildcards: cli/metrics.py, _base_filters; measurements_query.py, _build_filter_clauses, _in_or_eq; none in the Pareto by part and step: data/_sql_helpers.py, multi_filter_clauses
- whole station days: measurements_query.py, _STATION_DAY; cli/_time.py, resolve_since_until
- runs with a reading, also unfinished ones: _runs_duckdb_daemon.py, _create_views (measurement_facts); measurements_query.py, _YIELD_SQL, _TREND_SQL, _RETEST_SQL
- Pareto by part and step counts ended runs: runs_query.py and steps_query.py, pareto
- the development rule: measurements_query.py, _effective_phase, other_phase_in_view
- 30 days and the phases listed: metrics_page.py, _initial_filter_state, _PHASES
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- summary, --test-phase all and development, a part with only development runs
- --since 1h late in the evening in Denver: No data found; TZ=Europe/Berlin with and without --utc
- a run without a reading: missing in summary, listed by pareto; a run still going: Runs 1, FPY 0.0%
- an assert that failed and an error before the first reading: missing in summary, counted by pareto; a run without a limit (done): Runs 1, not passed
- observe of a value and of a waveform: no reading, run missing in summary; measure of True: a reading
- two runs without a serial number, failed then passed: FPY 50%, retest rate 0%
