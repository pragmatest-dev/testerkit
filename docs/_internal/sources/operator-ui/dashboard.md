# operator-ui/dashboard
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/dashboard.py
Decisions: none, Y408
Claims:
- a station card claims nothing about the instruments: src/testerkit/ui/pages/dashboard.py, _station_card
- the command that checks a station: src/testerkit/cli/station.py, station_check
- ten runs, no refresh of the list: src/testerkit/ui/pages/dashboard.py, dashboard_page, _render_recent_runs
- the empty states: src/testerkit/ui/pages/dashboard.py, _getting_started_card, dashboard_page
- only ended runs are listed: src/testerkit/ui/pages/dashboard.py, get_recent_runs
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- the screen with data and in an empty project; Start Test and a click on a run
- the Dashboard during a run: the run is not in the table
