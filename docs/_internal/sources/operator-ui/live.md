# operator-ui/live
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/live.py
- src/testerkit/ui/components/event_timeline.py
- src/testerkit/ui/components/channel_values.py
- src/testerkit/ui/components/file_streams.py
- src/testerkit/ui/shared/dialogs.py
Decisions: Y218 (97), Y218 (130)
Claims:
- the table and its columns, the Site column with a second site: src/testerkit/ui/pages/live.py, _SITE_COLUMNS, _show_sites
- the tabs and the site filter: src/testerkit/ui/pages/live.py, live_page, _on_site_change
- output of a run started elsewhere: src/testerkit/ui/pages/live.py, update_progress
- the kinds as switches: src/testerkit/ui/components/event_timeline.py, create_event_timeline
- the empty states: src/testerkit/ui/pages/live.py, _show_sites
- the step in flight and the steps done: src/testerkit/ui/shared/services.py, get_launch_sites
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- a launch of one unit and one of two, with questions; Site set to right: ?site=right
- an unknown launch id, and a launch refused before it started
- a launch of two sites, one waiting at led (2/4), the other at seat_board (0/4)
