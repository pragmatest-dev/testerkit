# operator-ui/custom-pages
Checked: f1fa48c8
Code:
- src/testerkit/ui/custom.py
- src/testerkit/ui/__init__.py
- src/testerkit/ui/shared/event_binding.py
- src/testerkit/ui/shared/layout.py
- src/testerkit/cli/serve_cmd.py
Decisions: Y258
Claims:
- which files are loaded, and what happens to a page that fails: custom.py, load_project_pages
- "the readings of both": event_binding.py, ui_channel_data (keyed by the channel name only)
- --reload watches ui/: serve_cmd.py, _run_server
- the time of the reading: src/testerkit/data/channels/models.py, ChannelSample.received_at
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- the page on a copy of examples/07-profiles: No reading yet; after pytest in another process, about 3.3 V
- ui/scope.py with a missing import: the output on the page, /scope answers 404, /bringup works
- a file added while serve runs: 404 without --reload, 200 with it
- the page with the time, after a run in another process: "3.472 V at 23:31:12", unchanged after the run ended
