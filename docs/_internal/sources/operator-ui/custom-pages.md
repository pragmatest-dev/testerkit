# operator-ui/custom-pages
Checked: f1fa48c8
Code:
- src/testerkit/ui/custom.py
- src/testerkit/ui/__init__.py
- src/testerkit/ui/shared/event_binding.py
- src/testerkit/ui/shared/layout.py
- src/testerkit/cli/serve_cmd.py
- src/testerkit/connect.py
- examples/07-profiles/tests/test_rail.py
Decisions: Y258, Y298, Y403, Y406
Claims:
- the names, the classes made from them, the chart theme and the defaults for tabs and fields: src/testerkit/ui/shared/theme.py and ui/static/theme.css; which functions bring the styles: tests/test_ui/test_theme.py
- the light and dark switch comes with create_layout (create_sidebar calls theme_switch); a page without it has no saved choice applied, so it stays light: src/testerkit/ui/shared/layout.py and theme.py
- the white cards on a grey page, the radius and shadow names, which have no Tailwind class: theme.css and class_names() in theme.py
- which files are loaded, and what happens to a page that fails: custom.py, load_project_pages
- "the readings of both": event_binding.py, ui_channel_data (keyed by the channel name only)
- --reload watches ui/: serve_cmd.py, _run_server
- the time of the reading: src/testerkit/data/channels/models.py, ChannelSample.received_at
- bind_channel_store, subscribe: event_binding.py; testerkit serve binds the channels itself: src/testerkit/api/app.py
- drawing from one timer: examples/09-instrument-streaming/scripts/live_monitor_ui.py, redraw
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- the page on a copy of examples/07-profiles: No reading yet; after pytest in another process, about 3.3 V
- ui/scope.py with a missing import: the output on the page, /scope answers 404, /bringup works
- a file added while serve runs: 404 without --reload, 200 with it
- the page with the time, after a run in another process: "3.472 V at 23:31:12", unchanged after the run ended
- scripts/bench_monitor.py with subscribe added, opened in a browser: the voltage changes, the events arrive, Ctrl-C ends it
- the example in the docstring of testerkit.ui as a page in ui/: "No reading yet", then "23.4 °C" after a value from another process
