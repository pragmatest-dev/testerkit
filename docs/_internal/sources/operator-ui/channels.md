# operator-ui/channels
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/channels/list.py
- src/testerkit/ui/pages/channels/detail.py
- src/testerkit/ui/shared/components.py
Decisions: none
Claims:
- columns, 50 samples, filters: src/testerkit/ui/pages/channels/list.py, build_channels_table, _apply_filters
- the four words: src/testerkit/ui/shared/components.py, LiveBadge
- Time and Offset: src/testerkit/ui/pages/channels/detail.py, _build_scalar_series
- an unknown name: src/testerkit/ui/pages/channels/detail.py, _render_no_stream_card
- Offset is the sample number: src/testerkit/data/channels/models.py, ChannelSample.sample_offset
- Since and Until of the list compare with a formatted HTML text: src/testerkit/ui/pages/channels/list.py, _apply_filters
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- the list with data, with none and with no match; the page of a signal during a run: idle, live, closed (open not run); the address
- the list with since=2099-01-01T00:00: all 4 rows; with until=2099-01-01T00:00: none
- testerkit channels dmm.dc_voltage --last-n 2, after one run of examples/07-profiles
