# analysis/asset-utilization
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/metrics_page.py
- src/testerkit/data/events.py
Decisions: none recorded
Claims:
- pairs of connect and disconnect, one per connection, role and address: metrics_page.py, _compute_instrument_utilization
- Since and Until are days of the serving computer, both included: metrics_page.py, _local_midnight
- a later run in the same session counts from its own start when the connection was made before Since: metrics_page.py, events(since=...); execution/instrument_events.py
- share: metrics_page.py, _render_assets_body
- no command, route or tool: cli/metrics.py, api/app.py, mcp/tools.py
Runs (one project, one test that waits one second, mocked dmm and psu):
- the Assets tab after twelve runs: 12 sessions, 13.2 s each, 50.0%; the runs took 13.0 s

Earlier runs (one project, a sequence of three steps, drivers that return made-up readings):
- a killed session: the time grew between two reads; with Until in the past it didn't
- testerkit events: connected before run.started, disconnected after run.ended
- testerkit events --event-type fixture.instrument_connected: two lines for a role in a session, counted once (_compute_instrument_utilization)
