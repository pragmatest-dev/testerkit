# analysis/pareto
Checked: f1fa48c8
Code:
- src/testerkit/analysis/runs_query.py
- src/testerkit/analysis/steps_query.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/analysis/measurement_facets.py
- src/testerkit/cli/metrics.py
- src/testerkit/api/app.py
- src/testerkit/mcp/tools.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: none recorded for the formulas on main
Claims:
- what fails and the total: pareto in the three query modules
- the measurement row has no part or station in the command: measurement_facets.py, ParetoRow.to_bucket_dict
- HTTP and MCP by measurement only: api/app.py, metrics_pareto; mcp/tools.py, metrics_tool
- 15 bars, running share of the shown ones: metrics_page.py, _fetch_pareto_data, _render_pareto_chart
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the ten boards by part, step and measurement
- a passed run with a retry is listed by step; a run without a reading is listed by part and step
- two failed readings in one attempt and one errored attempt: 2 by step, 2 by measurement
