# operator-ui/events
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/events/list.py
Decisions: none
Claims:
- the types offered, the limit, the summary: src/testerkit/ui/pages/events/list.py, _EVENT_TYPE_OPTIONS, MAX_EVENTS, _summarize
- since in the browser's zone, the address with its offset: src/testerkit/ui/pages/events/list.py, _read_since, events_page; since over HTTP and MCP is UTC, the latest that match: src/testerkit/mcp/tools.py, events_query
- newest first, milliseconds: src/testerkit/ui/pages/events/list.py, _newest_first, event_rows
- the session list and a session older than it: src/testerkit/ui/pages/events/list.py, _session_options; src/testerkit/ui/shared/services.py, query_sessions, get_session
- no live updates: src/testerkit/ui/pages/events/list.py, events_page
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- the list with and without filters, with none; the order with limit=5 and limit=3; a click on a row; the address
- testerkit events --event-type run.started --since 1d
