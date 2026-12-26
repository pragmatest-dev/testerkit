# integrations/grafana
Checked: d3a8a21b
Code:
- src/testerkit/grafana/cli.py
- src/testerkit/grafana/server.py
- src/testerkit/grafana/bootstrap.py
- src/testerkit/grafana/dashboards
Decisions: none recorded; point 18 (no hand-written queries)
Claims:
- keeps the data source: grafana/cli.py, _create_or_find_datasource
- replaces the dashboards: grafana/cli.py, _import_dashboards
- share of all runs: grafana/dashboards/yield_overview.json, First-Pass Yield Over Time
- file setup: grafana/bootstrap.py, render_provisioning, copy_dashboards
Runs (one project, simulated instruments):
- serve and setup against Grafana 12.4.1, with user and password: the output on the page (address changed)
- every dashboard opened in a browser: panels had data with All
- Yield Overview with a phase or a station, Event Log with an event type, Asset Utilization with an instrument: query error, No data
- Failure Pareto with a phase: data
- setup again with another port: Found existing datasource
- serve without python-dateutil: ModuleNotFoundError
- export, setup --grafana-home on an empty folder
- not run: a token
