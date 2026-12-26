# analysis/asset-utilization
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/metrics_page.py
- src/testerkit/data/events.py
Decisions: none recorded
Claims:
- pairs of connect and disconnect, role and address, Since and Until: metrics_page.py, _compute_instrument_utilization
- share: metrics_page.py, _render_assets_body
- no command, route or tool: cli/metrics.py, api/app.py, mcp/tools.py
Runs (one project, a sequence of three steps, drivers that return made-up readings):
- the Assets tab after twelve runs: 12 sessions, 39.2 s, 50.0%
- a killed session: the time grew between two reads; with Until in the past it didn't
- Until before every connection: all rows still there
- testerkit events: connected before run.started, disconnected after run.ended
- testerkit events --event-type fixture.instrument_connected: two lines for a role in a session; the one with a run ID is left out of the sum (_compute_instrument_utilization, connected)
