# operator-ui/parts
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/parts/list.py
- src/testerkit/ui/pages/parts/detail.py
- src/testerkit/ui/pages/parts/stations.py
- src/testerkit/ui/shared/services.py
- src/testerkit/ui/pages/parts/editor.py
Decisions: none
Claims:
- Versions tab: parts/detail.py
- "shows the part's direction": services.py, get_required_capabilities (char.direction)
- "isn't on that tab": services.py, get_compatible_stations_for_part
- no link to /parts/<part>/stations from the part page: grep of ui/ for the address; only requirements.py links to it
- Signals: src/testerkit/ui/shared/services.py, get_required_capabilities
- New and Edit open the editor: parts/list.py, parts/detail.py
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- /parts/buck_3v3: tabs, View opens the station
- /parts/buck_3v3/stations with a second station that has only a multimeter: Partial, 33%, missing dc_voltage input
- testerkit match --part-definition buck_3v3
