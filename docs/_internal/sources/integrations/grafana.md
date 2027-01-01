# integrations/grafana
Checked: d3a8a21b
Code:
- src/testerkit/grafana/cli.py
- src/testerkit/grafana/server.py
- src/testerkit/grafana/bootstrap.py
- src/testerkit/grafana/dashboards
Decisions: Y408, Y420; point 18 (no hand-written queries)
Claims:
- a data source with another address is updated: grafana/cli.py, _create_or_find_datasource
- replaces the dashboards: grafana/cli.py, _import_dashboards
- pass rate and first-pass yield: grafana/dashboards/yield_overview.json; tests/test_grafana_dashboards.py
- file setup: grafana/bootstrap.py, render_provisioning, copy_dashboards
Runs (five runs with a retest and an error, Grafana 12.4.1 in Docker):
- setup with one port, then with another: Updated datasource, address changed
- every dashboard opened in a browser: no query error
- Yield Overview with All, one phase, and two phases with a part and a station
- not run: a token, export, setup --grafana-home
