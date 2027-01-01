# stations/stations
Checked: 9ca1bf40
Code:
- examples/06-station-instruments (testerkit.yaml, stations)
- src/testerkit/models/station.py
- src/testerkit/copies.py
- src/testerkit/store.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/role_clashes.py
- src/testerkit/cli/runs.py
Decisions: Y38, Y62, Y63, Y96, Y167, Y189, Y408
Claims:
- "without it, the label is the id": src/testerkit/models/station.py, StationDefinition._name_defaults_to_the_id
- the settings table: src/testerkit/models/station.py, StationDefinition
- the selection order, "Upper and lower case don't matter": src/testerkit/copies.py, choose_station, _by_hostname; src/testerkit/store.py, same_hostname
- "the run connects to that station's addresses": src/testerkit/copies.py, choose_station
- "If the asset has a location, that one is saved": src/testerkit/store.py, overlay_station_asset
- "The computer's name is its own", time zone: src/testerkit/execution/run_scope.py, RunScope, station_time_at
Runs:
- the example with default_station, without it, with the BENCH-0002 asset on bench-pc-2, with two station files, with an unknown name and serial: the lines on the page
- two station files with one hostname: refused
- runs --json after a simulated run on an asset's computer and on a station with location and timezone
