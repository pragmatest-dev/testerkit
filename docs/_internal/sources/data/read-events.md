# data/read-events
Checked: f58d46fe
Code:
- src/testerkit/data/event_store.py
- src/testerkit/queries.py
- src/testerkit/mcp/server.py
- src/testerkit/mcp/tools.py
- src/testerkit/api/app.py
- src/testerkit/ui/pages/events/list.py
- src/testerkit/ui/pages/results/detail.py
- examples/08-waveform-evidence
Decisions: point 18 (data through the API and its wrappers)
Claims:
- "the latest 100 events that match, newest first": src/testerkit/data/event_store.py, EventStore.events; src/testerkit/ui/pages/events/list.py, _events_of, _newest_first
- "filters by session, not by run": src/testerkit/mcp/server.py, query_events
- "The address in the browser keeps the filters": src/testerkit/ui/pages/events/list.py, push_url_state
- "includes the events of the session around the run": src/testerkit/ui/pages/results/detail.py, _load_events
Runs:
- testerkit serve, a run's Events tab and the Events screen in a browser: the rows on the page
- events_tool(session_id, event_type="test.measurement"): events and count; GET /api/events with the same filter
- python list_events.py in a copy of examples/08-waveform-evidence: the output on the page
- list_events.py with `with queries.RunsQuery()`: the same lines, with the times and values of the new run

- 2026-12-25: commands `testerkit runs` (filters), `testerkit events` and `testerkit channels` run on main f1fa48c8 (src/testerkit/cli/runs.py, src/testerkit/cli/reads.py).
