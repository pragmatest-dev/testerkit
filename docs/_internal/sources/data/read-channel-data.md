# data/read-channel-data
Checked: 9edc7f8b
Code:
- src/testerkit/channels.py
- src/testerkit/data/channels/client.py
- src/testerkit/ui/pages/channels/list.py
- src/testerkit/ui/pages/channels/detail.py
- src/testerkit/ui/pages/results/detail.py
- examples/09-instrument-streaming
Decisions: point 18 (data through the API and its wrappers)
Claims:
- the arguments: src/testerkit/channels.py, query
- "gets the newest sample next": src/testerkit/channels.py, latest
- "the samples of the last interval are not delivered": src/testerkit/channels.py, _throttle_batches
- "the first batch has the last 30 seconds": src/testerkit/channels.py, window
- "The chart grows while samples arrive": src/testerkit/ui/pages/channels/detail.py, _on_live, _redraw_live
- "one without is read as UTC": src/testerkit/data/channels/index.py, _to_utc
- "those of all sessions": src/testerkit/channels.py, query
Runs:
- scripts/live_dmm_monitor.py in a copy of examples/09-instrument-streaming, then the query, latest and live code of the page: the outputs on the page
- channels.live with max_hz=1 on 150 samples: 114 delivered
- channels.window: one batch of history
- testerkit serve: the Channels screen and the page of dmm.voltage in a browser
- channels.query after two sessions: samples of both; received_at in local time; start with a zone, without a zone, and as text (AttributeError)

- 2026-12-25: commands `testerkit runs` (filters), `testerkit events` and `testerkit channels` run on main f1fa48c8 (src/testerkit/cli/runs.py, src/testerkit/cli/reads.py).
