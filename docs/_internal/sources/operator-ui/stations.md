# operator-ui/stations
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/stations/list.py
- src/testerkit/ui/pages/stations/detail.py
- src/testerkit/ui/shared/services.py
Decisions: none
Claims:
- Versions tab, observed rows open: stations/detail.py, stations/list.py
- Configured, Observed: services.py, stations_with_provenance
- "Mocked" or empty: stations/detail.py, instruments tab (status from inst.mock)
- the command that checks a station: src/testerkit/cli/station.py, station_check
- "up to 20 runs ... newest 100": stations/detail.py, _render_runs_tab
- New and Edit open the editor: stations/list.py, stations/detail.py
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- filter Observed kept after a reload; a run on a station whose file was then removed is Observed and its row opens nothing
- a file with an unknown key: row Error, /stations?status=problems
- Start Test opens /launch?station=bench_01
