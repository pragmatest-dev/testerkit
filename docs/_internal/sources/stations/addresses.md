# stations/addresses
Checked: daebbc7a
Code:
- examples/06-station-instruments (stations)
- src/testerkit/instruments/lifecycle.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/locks.py
- src/testerkit/cli/_setup.py
- src/testerkit/store.py
Decisions: Y38, Y57, Y189
Claims:
- "creates the class with this text as its only argument", PyVISA without a driver, pyvisa-py: src/testerkit/instruments/lifecycle.py, load_and_connect; src/testerkit/instruments/pool.py, _resolve_driver_class
- "compares addresses as text": src/testerkit/instruments/pool.py, InstrumentPool._resource_of; src/testerkit/instruments/locks.py, _sanitize_resource; src/testerkit/cli/_setup.py, _answer_for
- the asset's addresses replace the station's: src/testerkit/store.py, overlay_station_asset
- the VISA forms: PyVISA documentation, VISA resource names
Runs:
- station check of roles without a driver, pyvisa-py not installed: not reachable
- the VISA forms parsed by pyvisa.rname; TCPIP:: becomes TCPIP0::...::inst0::INSTR
- setup over a file with the short form: listed as a change
