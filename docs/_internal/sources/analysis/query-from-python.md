# analysis/query-from-python
Checked: d3a8a21b
Code:
- src/testerkit/queries.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/analysis/steps_query.py
- src/testerkit/analysis/measurements_query.py
Decisions: the reason is the docstring of testerkit.queries, Y408
Claims:
- "50 unless you set limit", "Runs that have not ended": RunsQuery.list_recent
- "at most 5000 points", no order: MeasurementsQuery.parametric
- "development left out": MeasurementsQuery.yield_summary
- "1d gives an error": a run
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- the three scripts, as on the page, on three units
