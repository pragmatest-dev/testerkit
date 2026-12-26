# get-started/tutorial/real-instruments
Checked: 644d438b
Code:
- src/testerkit/instruments/pool.py
- src/testerkit/cli/station.py
- src/testerkit/cli/discover_cmd.py
Decisions: Y38, Y198
Claims:
- "asks who they are, and switches nothing on": src/testerkit/cli/station.py, station check; command log of the simulated instruments has only *IDN?
Runs:
- the driver of the page against two simulated SCPI instruments over TCP (pyvisa-py), addresses replaced on the page
- one meter, conftest.py of the page, open leads: v_rail = 0.0002 V failed
- testerkit station check: as on the page
- nothing connected: 3 failed, 1 passed; the log ends each test with OUTP OFF
- board simulated: 4 passed
- git add, git commit, --rehearse, production run: 4 passed each
- production without a serial number: asked for it
