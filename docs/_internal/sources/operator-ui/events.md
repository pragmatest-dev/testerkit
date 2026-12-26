# operator-ui/events
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/events/list.py
Decisions: none
Claims:
- the types offered, the limit, the summary: src/testerkit/ui/pages/events/list.py, _EVENT_TYPE_OPTIONS, MAX_EVENTS, _summarize
- since is UTC, the latest that match: src/testerkit/mcp/tools.py, events_query
- no live updates: src/testerkit/ui/pages/events/list.py, events_page
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- the list with and without filters, with none; the order with limit=5 and limit=3; a click on a row; the address
- since=2026-12-26T06:16:00 and 06:18:00 around a run at 06:17:02 UTC: 1 event, 0 events
- testerkit events --event-type run.started --since 1d
